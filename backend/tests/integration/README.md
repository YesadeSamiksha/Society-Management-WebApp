# Backend Tests

## 1. Unit & Mocked API Tests (Default — No Atlas Connection)

```powershell
cd backend
.\.venv\Scripts\python.exe -m pytest tests/ -v
```

`tests/integration/` is automatically skipped unless `RUN_MONGO_INTEGRATION=1` is set.

## 2. MongoDB Atlas Integration Tests (Opt-In — `society_management_test` Only)

Safety guards enforce:
- `RUN_MONGO_INTEGRATION=1` must be set explicitly.
- `MONGODB_TEST_DB_NAME` must equal `society_management_test` (`society_management_dev` and all other DB names are rejected).
- No `drop_database()` or collection drops; only records created by the test run are deleted.

```powershell
cd backend
$env:RUN_MONGO_INTEGRATION="1"
$env:MONGODB_TEST_DB_NAME="society_management_test"
.\.venv\Scripts\python.exe -m pytest tests/integration/ -v
```
