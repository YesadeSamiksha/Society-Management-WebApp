import asyncio
from datetime import date, datetime, time, timezone
from decimal import Decimal
from pathlib import Path
from bson import ObjectId
from pymongo import ReturnDocument
from pymongo.asynchronous.client_session import AsyncClientSession
from pymongo.asynchronous.database import AsyncDatabase
from pymongo.errors import DuplicateKeyError

from app.core.config import get_settings
from app.db.client import get_client
from app.db.decimal_utils import round_currency, to_decimal, to_decimal128
from app.db.tenant import tenant_counter_id, tenant_query, tenant_storage_key
from app.db.tx_utils import OptimisticConcurrencyError, run_in_transaction
from app.schemas.billing import BillDistributionRequest, BillGenerateRequest, BulkBillGenerateRequest
from app.services.audit_service import write_audit_log
from app.services.journal_posting_service import post_operational_gl_event
from app.services.ledger_service import record_ledger_entry
from app.services.maintenance_config_service import compute_configured_line_items
from app.services.document_service import (
    build_bill_merge_context,
    convert_docx_bytes_to_pdf,
    render_bill_docx_from_template,
)
from app.services.interest_engine import calculate_daily_simple_interest, compute_distribution_schedule
from app.services.storage_service import StorageService
from app.utils.amount_in_words import amount_in_words


def _to_utc_dt(d: date) -> datetime:
    return datetime.combine(d, time.min, tzinfo=timezone.utc)


async def generate_bill(
    db: AsyncDatabase,
    req: BillGenerateRequest,
    society_id: ObjectId | None = None,
) -> dict:
    client = get_client()
    flat_oid = ObjectId(req.flat_id)

    async def _tx(session: AsyncClientSession) -> dict:
        now_utc = datetime.now(timezone.utc)
        flat = await db.flats.find_one(tenant_query(society_id, {"_id": flat_oid}), session=session)
        if not flat:
            raise ValueError("Flat not found.")
        eff_society_id = society_id if society_id is not None else flat.get("society_id")
        resident = await db.residents.find_one(
            {"flat_id": flat_oid, "is_active": True, "is_primary": True},
            session=session,
        )
        counter_id = tenant_counter_id(eff_society_id, f"bill_{req.period_year}_{req.period_month:02d}")
        c_res = await db.counters.find_one_and_update(
            {"_id": counter_id},
            {"$inc": {"seq": 1}, "$set": {"updated_at": now_utc}},
            upsert=True,
            return_document=ReturnDocument.AFTER,
            session=session,
        )
        bill_number = f"{str(req.period_year)[2:]}{req.period_month:02d}{c_res['seq']:03d}"

        if req.use_configured_charges:
            stored_line_items = await compute_configured_line_items(
                db,
                eff_society_id,
                flat,
                req.bill_date,
                charge_codes=req.charge_codes,
                session=session,
            )
            current_charges = sum((to_decimal(item["amount"]) for item in stored_line_items), Decimal("0.00"))
        else:
            explicit_items = req.line_items or []
            stored_line_items = [
                {
                    "code": item.code,
                    "description": item.description,
                    "amount": to_decimal128(item.amount),
                }
                for item in explicit_items
            ]
            current_charges = sum((item.amount for item in explicit_items), Decimal("0.00"))
        total_payable = round_currency(req.previous_outstanding_principal + current_charges)
        bill_month_label = date(req.period_year, req.period_month, 1).strftime("%B %y")

        doc = {
            "bill_number": bill_number,
            "flat_id": flat_oid,
            "resident_id": resident["_id"] if resident else None,
            "period_year": req.period_year,
            "period_month": req.period_month,
            "bill_month_label": bill_month_label,
            "bill_date": _to_utc_dt(req.bill_date),
            "line_items": stored_line_items,
            "previous_outstanding_principal": to_decimal128(req.previous_outstanding_principal),
            "current_charges": to_decimal128(current_charges),
            "accumulated_interest": to_decimal128("0.00"),
            "total_accrued_interest": to_decimal128("0.00"),
            "total_payable": to_decimal128(total_payable),
            "paid_principal": to_decimal128("0.00"),
            "paid_interest": to_decimal128("0.00"),
            "paid_current_charges": to_decimal128("0.00"),
            "paid_amount": to_decimal128("0.00"),
            "balance_due": to_decimal128(total_payable),
            "distribution_status": "undistributed",
            "distribution_date": None,
            "due_date": None,
            "interest_accrual_start_date": None,
            "last_interest_accrued_through_date": None,
            "status": "undistributed",
            "original_amount_in_words": amount_in_words(total_payable),
            "amount_in_words": amount_in_words(total_payable),
            "docx_storage_key": None,
            "pdf_storage_key": None,
            "version": 1,
            "generated_at": now_utc,
            "updated_at": now_utc,
        }
        if eff_society_id is not None:
            doc["society_id"] = eff_society_id
        res = await db.bills.insert_one(doc, session=session)
        await record_ledger_entry(
            db,
            society_id=eff_society_id,
            flat_id=flat_oid,
            resident_id=doc["resident_id"],
            transaction_date=req.bill_date,
            entry_type="bill",
            source_type="bill",
            source_id=res.inserted_id,
            description=f"Maintenance Bill ({bill_month_label})",
            debit=round_currency(current_charges),
            reference_number=bill_number,
            metadata={"bill_id": str(res.inserted_id), "period": f"{req.period_year}-{req.period_month:02d}"},
            session=session,
        )
        await post_operational_gl_event(
            db,
            society_id=eff_society_id,
            event_date=req.bill_date,
            voucher_type="Billing",
            narration=f"Maintenance Bill {bill_number} ({bill_month_label})",
            debit_event_key="member_receivables_control",
            credit_event_key="maintenance_income",
            amount=round_currency(current_charges),
            source_module="billing",
            source_id=res.inserted_id,
            actor="system",
            party_type="flat",
            party_id=str(flat_oid),
            reference=bill_number,
            session=session,
        )
        await write_audit_log(
            db,
            action="bill.generated",
            entity_type="bill",
            entity_id=res.inserted_id,
            metadata={"flat_id": flat_oid, "bill_id": res.inserted_id, "bill_number": bill_number},
            session=session,
            society_id=eff_society_id,
        )
        doc["_id"] = res.inserted_id
        return doc

    return await run_in_transaction(client, _tx)


async def record_bill_distributions(
    db: AsyncDatabase,
    req: BillDistributionRequest,
    society_id: ObjectId | None = None,
) -> int:
    client = get_client()
    schedule = compute_distribution_schedule(req.distribution_date)

    async def _tx(session: AsyncClientSession) -> int:
        now_utc = datetime.now(timezone.utc)
        updated_count = 0
        for b_id in req.bill_ids:
            bill_oid = ObjectId(b_id)
            bill = await db.bills.find_one(tenant_query(society_id, {"_id": bill_oid}), session=session)
            if not bill:
                raise ValueError(f"Bill {b_id} not found.")
            if bill.get("distribution_status") == "distributed":
                raise ValueError(f"Bill {b_id} is already distributed.")

            bill_version = int(bill.get("version", 0))
            await db.bill_distributions.insert_one(
                {
                    "bill_id": bill_oid,
                    "flat_id": bill["flat_id"],
                    "distribution_date": _to_utc_dt(schedule.distribution_date),
                    "due_date": _to_utc_dt(schedule.due_date),
                    "interest_accrual_start_date": _to_utc_dt(schedule.interest_accrual_start_date),
                    "grace_period_days": 30,
                    "created_at": now_utc,
                },
                session=session,
            )
            upd = await db.bills.update_one(
                {"_id": bill_oid, "version": bill_version},
                {
                    "$set": {
                        "distribution_status": "distributed",
                        "distribution_date": _to_utc_dt(schedule.distribution_date),
                        "due_date": _to_utc_dt(schedule.due_date),
                        "interest_accrual_start_date": _to_utc_dt(schedule.interest_accrual_start_date),
                        "status": "within_deadline",
                        "updated_at": now_utc,
                    },
                    "$inc": {"version": 1},
                },
                session=session,
            )
            if upd.matched_count == 0:
                raise OptimisticConcurrencyError("Bill modified concurrently during distribution.")
            await write_audit_log(
                db,
                action="bill.distributed",
                entity_type="bill",
                entity_id=bill_oid,
                metadata={"flat_id": bill["flat_id"], "bill_id": bill_oid, "status": "distributed"},
                session=session,
                society_id=society_id if society_id is not None else bill.get("society_id"),
            )
            updated_count += 1
        return updated_count

    return await run_in_transaction(client, _tx)


async def accrue_interest_for_bill(db: AsyncDatabase, bill_oid: ObjectId, as_of_date: date) -> Decimal | None:
    """Accrue daily simple interest for a single bill inside its own ACID transaction."""
    client = get_client()

    async def _tx(session: AsyncClientSession) -> Decimal | None:
        now_utc = datetime.now(timezone.utc)
        bill = await db.bills.find_one({"_id": bill_oid}, session=session)
        if (
            not bill
            or bill.get("distribution_status") != "distributed"
            or bill.get("status") == "paid"
            or bill.get("balance_reconciled") is False
            or bill.get("status") == "unreconciled_historical"
        ):
            return None

        bill_version = int(bill.get("version", 0))
        principal = to_decimal(bill["previous_outstanding_principal"])
        accrual_start_dt = bill["interest_accrual_start_date"].date() if bill.get("interest_accrual_start_date") else None
        last_dt = bill["last_interest_accrued_through_date"].date() if bill.get("last_interest_accrued_through_date") else None

        res = calculate_daily_simple_interest(
            outstanding_principal=principal,
            interest_accrual_start_date=accrual_start_dt,
            last_accrued_through_date=last_dt,
            as_of_date=as_of_date,
        )
        if res is None:
            return None

        int_res = await db.interest_ledger.insert_one(
            {
                "bill_id": bill["_id"],
                "flat_id": bill["flat_id"],
                "entry_type": "accrual",
                "period_start_date": _to_utc_dt(res.period_start_date),
                "period_end_date": _to_utc_dt(res.period_end_date),
                "eligible_overdue_days": res.eligible_overdue_days,
                "outstanding_principal_snapshot": to_decimal128(res.principal_snapshot),
                "annual_rate": to_decimal128("0.12"),
                "day_count_basis": 360,
                "calculated_interest": to_decimal128(res.raw_interest),
                "rounded_interest": to_decimal128(res.rounded_interest),
                "trigger_type": "manual_accrual",
                "posted_at": now_utc,
            },
            session=session,
        )
        await record_ledger_entry(
            db,
            society_id=bill.get("society_id"),
            flat_id=bill["flat_id"],
            resident_id=bill.get("resident_id"),
            transaction_date=as_of_date,
            entry_type="interest",
            source_type="interest_ledger",
            source_id=int_res.inserted_id,
            description=f"Simple Interest Accrual ({bill['bill_number']})",
            debit=res.rounded_interest,
            reference_number=bill["bill_number"],
            metadata={"bill_id": str(bill["_id"]), "overdue_days": res.eligible_overdue_days},
            session=session,
        )
        await post_operational_gl_event(
            db,
            society_id=bill.get("society_id"),
            event_date=as_of_date,
            voucher_type="Billing",
            narration=f"Interest Accrual on Bill {bill['bill_number']}",
            debit_event_key="member_receivables_control",
            credit_event_key="interest_income",
            amount=res.rounded_interest,
            source_module="interest",
            source_id=int_res.inserted_id,
            actor="system",
            party_type="flat",
            party_id=str(bill["flat_id"]),
            reference=bill["bill_number"],
            session=session,
        )

        new_acc = to_decimal(bill["accumulated_interest"]) + res.raw_interest
        new_tot_acc = to_decimal(bill.get("total_accrued_interest", bill["accumulated_interest"])) + res.raw_interest
        unpaid_current = to_decimal(bill["current_charges"]) - to_decimal(bill.get("paid_current_charges", "0.00"))
        approved_credit = to_decimal(bill.get("approved_credit_applied", "0.00"))
        new_bal = max(Decimal("0.00"), round_currency(principal + new_acc + unpaid_current - approved_credit))
        new_total_payable = round_currency(principal + new_acc + to_decimal(bill["current_charges"]))

        upd = await db.bills.update_one(
            {"_id": bill["_id"], "version": bill_version},
            {
                "$set": {
                    "accumulated_interest": to_decimal128(new_acc),
                    "total_accrued_interest": to_decimal128(new_tot_acc),
                    "total_payable": to_decimal128(new_total_payable),
                    "balance_due": to_decimal128(new_bal),
                    "amount_in_words": amount_in_words(new_total_payable),
                    "last_interest_accrued_through_date": _to_utc_dt(res.period_end_date),
                    "status": "overdue",
                    "updated_at": now_utc,
                },
                "$inc": {"version": 1},
            },
            session=session,
        )
        if upd.matched_count == 0:
            raise OptimisticConcurrencyError("Bill modified concurrently during interest accrual.")
        return res.rounded_interest

    return await run_in_transaction(client, _tx)


async def accrue_interest_as_of(
    db: AsyncDatabase,
    as_of_date: date,
    society_id: ObjectId | None = None,
) -> dict:
    """Process interest accrual per bill so each bill commits in its own isolated ACID transaction."""
    bill_ids = await db.bills.distinct(
        "_id",
        tenant_query(society_id, {"distribution_status": "distributed", "status": {"$ne": "paid"}}),
    )
    posted_count = 0
    total_posted = Decimal("0.00")

    for bill_oid in bill_ids:
        posted = await accrue_interest_for_bill(db, bill_oid, as_of_date)
        if posted is not None:
            posted_count += 1
            total_posted += posted

    return {"posted_bills": posted_count, "total_interest_posted": str(round_currency(total_posted))}


async def bulk_generate_bills(
    db: AsyncDatabase,
    req: BulkBillGenerateRequest,
    society_id: ObjectId | None = None,
) -> dict:
    """Generate bills for selected flats or all occupied flats for the given period."""
    if req.flat_ids is not None:
        target_flats = [ObjectId(fid) for fid in req.flat_ids]
    else:
        target_flats = await db.flats.distinct("_id", tenant_query(society_id, {"status": "occupied"}))

    created_ids: list[str] = []
    skipped_count = 0

    for flat_oid in target_flats:
        existing = await db.bills.find_one(
            tenant_query(society_id, {"flat_id": flat_oid, "period_year": req.period_year, "period_month": req.period_month})
        )
        if existing is not None:
            skipped_count += 1
            continue

        # Carry forward previous unpaid principal from latest prior bill if any
        latest_prev = await db.bills.find_one(tenant_query(society_id, {"flat_id": flat_oid}))
        prev_principal = (
            to_decimal(latest_prev["previous_outstanding_principal"])
            if latest_prev
            else Decimal("0.00")
        )
        single_req = BillGenerateRequest(
            flat_id=str(flat_oid),
            period_year=req.period_year,
            period_month=req.period_month,
            bill_date=req.bill_date,
            previous_outstanding_principal=prev_principal,
            line_items=req.line_items,
            use_configured_charges=req.use_configured_charges,
            charge_codes=req.charge_codes,
        )
        try:
            doc = await generate_bill(db, single_req, society_id=society_id)
            created_ids.append(str(doc["_id"]))
        except DuplicateKeyError:
            skipped_count += 1

    return {"generated_count": len(created_ids), "skipped_count": skipped_count, "bill_ids": created_ids}


async def render_and_store_bill_document(
    db: AsyncDatabase,
    bill_id: str,
    fmt: str = "docx",
    society_id: ObjectId | None = None,
) -> tuple[bytes, str]:
    """Render bill DOCX (from original template) or PDF, store in private StorageService, and return bytes + filename."""
    if not ObjectId.is_valid(bill_id):
        raise ValueError("Invalid bill ID.")
    bill_oid = ObjectId(bill_id)
    bill = await db.bills.find_one(tenant_query(society_id, {"_id": bill_oid}))
    if not bill:
        raise ValueError("Bill not found.")
    eff_society_id = society_id if society_id is not None else bill.get("society_id")

    flat = await db.flats.find_one({"_id": bill["flat_id"]})
    if not flat:
        raise ValueError("Associated flat not found.")

    resident = None
    if bill.get("resident_id"):
        resident = await db.residents.find_one({"_id": bill["resident_id"], "flat_id": flat["_id"]})
    if resident is None:
        resident = await db.residents.find_one({"flat_id": flat["_id"], "is_active": True, "is_primary": True})

    settings = get_settings()
    template_path = settings.resolved_templates_dir / "Invoice Bill Format_Final.docx"
    context = build_bill_merge_context(bill, flat, resident)
    docx_bytes = await asyncio.to_thread(render_bill_docx_from_template, template_path, context)

    storage = StorageService()
    docx_key = tenant_storage_key(eff_society_id, f"bills/{bill['bill_number']}_{bill_id}.docx")
    await asyncio.to_thread(
        storage.put_bytes,
        docx_key,
        docx_bytes,
        "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    )
    update_fields: dict = {"docx_storage_key": docx_key, "updated_at": datetime.now(timezone.utc)}

    if fmt == "pdf":
        pdf_bytes = await asyncio.to_thread(convert_docx_bytes_to_pdf, docx_bytes)
        pdf_key = f"bills/{bill['bill_number']}_{bill_id}.pdf"
        await asyncio.to_thread(storage.put_bytes, pdf_key, pdf_bytes, "application/pdf")
        update_fields["pdf_storage_key"] = pdf_key
        await db.bills.update_one({"_id": bill_oid}, {"$set": update_fields})
        await write_audit_log(
            db,
            action="bill.pdf_generated",
            entity_type="bill",
            entity_id=bill_oid,
            metadata={"flat_id": flat["_id"], "bill_id": bill_oid, "bill_number": bill["bill_number"]},
            society_id=eff_society_id,
        )
        return pdf_bytes, f"Bill_{bill['bill_number']}.pdf"

    await db.bills.update_one({"_id": bill_oid}, {"$set": update_fields})
    await write_audit_log(
        db,
        action="bill.docx_generated",
        entity_type="bill",
        entity_id=bill_oid,
        metadata={"flat_id": flat["_id"], "bill_id": bill_oid, "bill_number": bill["bill_number"]},
        society_id=eff_society_id,
    )
    return docx_bytes, f"Bill_{bill['bill_number']}.docx"
