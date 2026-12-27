export interface SocietyProfile {
  name: string;
  registrationNo: string;
  registrationDate: string;
  pan: string;
  tan: string;
  gstin: string;
  address: string;
  city: string;
  state: string;
  pincode: string;
  email: string;
  phone: string;
  totalWings: number;
  totalUnits: number;
  financialYearStart: string;
}

export interface WingItem {
  id: string;
  code: string;
  name: string;
  floors: number;
  unitsPerFloor: number;
  totalUnits: number;
  occupiedUnits: number;
  supervisor: string;
}

export interface UnitItem {
  id: string;
  flatNumber: string;
  wing: string;
  floor: number;
  type: "2 BHK" | "3 BHK" | "4 BHK" | "Shop";
  areaSqft: number;
  occupancy: "Owner Occupied" | "Tenant Occupied" | "Vacant";
  ownerName: string;
  outstanding: number;
}

export interface MemberItem {
  id: string;
  name: string;
  flatNumber: string;
  role: "Owner" | "Co-Owner" | "Tenant";
  phone: string;
  email: string;
  shareCertNo: string;
  moveInDate: string;
  status: "Active" | "Inactive";
}

export interface CommitteeMemberItem {
  id: string;
  name: string;
  designation: "Chairman" | "Hon. Secretary" | "Treasurer" | "Joint Secretary" | "Committee Member";
  flatNumber: string;
  phone: string;
  tenureFrom: string;
  tenureTo: string;
  status: "Active" | "Term Ending";
}

export interface StaffItem {
  id: string;
  empCode: string;
  name: string;
  department: "Security" | "Housekeeping" | "Maintenance" | "Office";
  role: string;
  shift: "Morning (7 AM–3 PM)" | "Evening (3 PM–11 PM)" | "Night (11 PM–7 AM)" | "General (9 AM–6 PM)";
  phone: string;
  salary: number;
  status: "Active" | "On Leave";
}

export interface VendorItem {
  id: string;
  name: string;
  category: "Lift AMC" | "Security Agency" | "Housekeeping" | "Water Tanker" | "Electrical" | "Plumbing";
  contactPerson: string;
  phone: string;
  gstin: string;
  contractEnd: string;
  monthlyRetainer: number;
  status: "Active" | "Renewal Due";
}

export const INITIAL_SOCIETY_PROFILE: SocietyProfile = {
  name: "Greenfield Residency Co-operative Housing Society Ltd.",
  registrationNo: "MUM/WP/HSG/(TC)/14892/2018-19",
  registrationDate: "2018-06-14",
  pan: "AABAG4821K",
  tan: "MUMG19284C",
  gstin: "27AABAG4821K1Z5",
  address: "Plot 42, Sector 18, Palm Beach Road, Nerul",
  city: "Navi Mumbai",
  state: "Maharashtra",
  pincode: "400706",
  email: "office@greenfieldresidency.example.in",
  phone: "+91 22 2770 4412",
  totalWings: 4,
  totalUnits: 96,
  financialYearStart: "April",
};

export const INITIAL_WINGS: WingItem[] = [
  { id: "w-a", code: "A", name: "Wing A — Gulmohar", floors: 6, unitsPerFloor: 4, totalUnits: 24, occupiedUnits: 23, supervisor: "Ramesh Patil" },
  { id: "w-b", code: "B", name: "Wing B — Banyan", floors: 6, unitsPerFloor: 4, totalUnits: 24, occupiedUnits: 24, supervisor: "Ramesh Patil" },
  { id: "w-c", code: "C", name: "Wing C — Cedar", floors: 6, unitsPerFloor: 4, totalUnits: 24, occupiedUnits: 22, supervisor: "Suresh Nair" },
  { id: "w-d", code: "D", name: "Wing D — Deodar", floors: 6, unitsPerFloor: 4, totalUnits: 24, occupiedUnits: 23, supervisor: "Suresh Nair" },
];

export const INITIAL_UNITS: UnitItem[] = [
  { id: "u-1", flatNumber: "A-101", wing: "A", floor: 1, type: "2 BHK", areaSqft: 980, occupancy: "Owner Occupied", ownerName: "Rajesh Sharma", outstanding: 0 },
  { id: "u-2", flatNumber: "A-102", wing: "A", floor: 1, type: "2 BHK", areaSqft: 980, occupancy: "Tenant Occupied", ownerName: "Meera Deshmukh", outstanding: 4850 },
  { id: "u-3", flatNumber: "A-402", wing: "A", floor: 4, type: "3 BHK", areaSqft: 1320, occupancy: "Owner Occupied", ownerName: "Vikram Joshi", outstanding: 4250 },
  { id: "u-4", flatNumber: "B-201", wing: "B", floor: 2, type: "2 BHK", areaSqft: 980, occupancy: "Owner Occupied", ownerName: "Anil Gokhale", outstanding: 12400 },
  { id: "u-5", flatNumber: "B-304", wing: "B", floor: 3, type: "3 BHK", areaSqft: 1320, occupancy: "Owner Occupied", ownerName: "Kavita Iyer", outstanding: 0 },
  { id: "u-6", flatNumber: "C-103", wing: "C", floor: 1, type: "2 BHK", areaSqft: 980, occupancy: "Vacant", ownerName: "Prakash Menon", outstanding: 9120 },
  { id: "u-7", flatNumber: "C-502", wing: "C", floor: 5, type: "3 BHK", areaSqft: 1320, occupancy: "Owner Occupied", ownerName: "Neha Kapoor", outstanding: 0 },
  { id: "u-8", flatNumber: "D-204", wing: "D", floor: 2, type: "4 BHK", areaSqft: 1680, occupancy: "Owner Occupied", ownerName: "Sanjay Bansal", outstanding: 6500 },
  { id: "u-9", flatNumber: "D-001", wing: "D", floor: 0, type: "Shop", areaSqft: 420, occupancy: "Tenant Occupied", ownerName: "Mahesh Traders", outstanding: 3200 },
];

export const INITIAL_MEMBERS: MemberItem[] = [
  { id: "m-1", name: "Rajesh Sharma", flatNumber: "A-101", role: "Owner", phone: "98201 11223", email: "rajesh.sharma@example.in", shareCertNo: "SC-001", moveInDate: "2019-03-10", status: "Active" },
  { id: "m-2", name: "Meera Deshmukh", flatNumber: "A-102", role: "Owner", phone: "98201 22334", email: "meera.d@example.in", shareCertNo: "SC-002", moveInDate: "2019-05-18", status: "Active" },
  { id: "m-3", name: "Vikram Joshi", flatNumber: "A-402", role: "Owner", phone: "98201 33445", email: "vikram.joshi@example.in", shareCertNo: "SC-014", moveInDate: "2020-01-12", status: "Active" },
  { id: "m-4", name: "Anil Gokhale", flatNumber: "B-201", role: "Owner", phone: "98201 44556", email: "anil.gokhale@example.in", shareCertNo: "SC-029", moveInDate: "2019-08-02", status: "Active" },
  { id: "m-5", name: "Kavita Iyer", flatNumber: "B-304", role: "Owner", phone: "98201 55667", email: "kavita.iyer@example.in", shareCertNo: "SC-036", moveInDate: "2021-11-22", status: "Active" },
  { id: "m-6", name: "Rohan Verma", flatNumber: "A-102", role: "Tenant", phone: "98201 66778", email: "rohan.v@example.in", shareCertNo: "—", moveInDate: "2025-04-01", status: "Active" },
  { id: "m-7", name: "Sanjay Bansal", flatNumber: "D-204", role: "Owner", phone: "98201 77889", email: "sanjay.b@example.in", shareCertNo: "SC-080", moveInDate: "2019-04-15", status: "Active" },
];

export const INITIAL_COMMITTEE: CommitteeMemberItem[] = [
  { id: "cm-1", name: "Dr. Ashok Kulkarni", designation: "Chairman", flatNumber: "B-601", phone: "98200 10001", tenureFrom: "2024-09-01", tenureTo: "2029-08-31", status: "Active" },
  { id: "cm-2", name: "Arvind Kulkarni", designation: "Hon. Secretary", flatNumber: "A-502", phone: "98200 10002", tenureFrom: "2024-09-01", tenureTo: "2029-08-31", status: "Active" },
  { id: "cm-3", name: "Sunita Deshpande", designation: "Treasurer", flatNumber: "C-401", phone: "98200 10003", tenureFrom: "2024-09-01", tenureTo: "2029-08-31", status: "Active" },
  { id: "cm-4", name: "Deepak Malhotra", designation: "Joint Secretary", flatNumber: "D-302", phone: "98200 10004", tenureFrom: "2024-09-01", tenureTo: "2029-08-31", status: "Active" },
  { id: "cm-5", name: "Priya Nair", designation: "Committee Member", flatNumber: "B-104", phone: "98200 10005", tenureFrom: "2024-09-01", tenureTo: "2027-03-31", status: "Term Ending" },
];

export const INITIAL_STAFF: StaffItem[] = [
  { id: "st-1", empCode: "EMP-01", name: "Ramesh Patil", department: "Office", role: "Society Manager", shift: "General (9 AM–6 PM)", phone: "98190 11001", salary: 32000, status: "Active" },
  { id: "st-2", empCode: "EMP-02", name: "Ganesh Shinde", department: "Security", role: "Head Security Guard", shift: "Morning (7 AM–3 PM)", phone: "98190 11002", salary: 19500, status: "Active" },
  { id: "st-3", empCode: "EMP-03", name: "Mahesh Pawar", department: "Maintenance", role: "Electrician & Plumber", shift: "General (9 AM–6 PM)", phone: "98190 11003", salary: 24000, status: "Active" },
  { id: "st-4", empCode: "EMP-04", name: "Lakshmi Devi", department: "Housekeeping", role: "Housekeeping Lead", shift: "Morning (7 AM–3 PM)", phone: "98190 11004", salary: 16500, status: "Active" },
  { id: "st-5", empCode: "EMP-05", name: "Kiran Jadhav", department: "Security", role: "Gate Security", shift: "Night (11 PM–7 AM)", phone: "98190 11005", salary: 18000, status: "On Leave" },
];

export const INITIAL_VENDORS: VendorItem[] = [
  { id: "v-1", name: "Kone Elevator India Pvt. Ltd.", category: "Lift AMC", contactPerson: "Nitin Sawant", phone: "98211 30001", gstin: "27AAACK1234F1Z2", contractEnd: "2027-03-31", monthlyRetainer: 28500, status: "Active" },
  { id: "v-2", name: "ShieldGuard Security Services", category: "Security Agency", contactPerson: "Capt. V. Rao", phone: "98211 30002", gstin: "27AABCS8821D1Z9", contractEnd: "2027-01-31", monthlyRetainer: 78000, status: "Renewal Due" },
  { id: "v-3", name: "CleanSweep Facility Solutions", category: "Housekeeping", contactPerson: "Prakash More", phone: "98211 30003", gstin: "27AACFC4412E1Z4", contractEnd: "2027-06-30", monthlyRetainer: 52000, status: "Active" },
  { id: "v-4", name: "HydroPure Water Supply", category: "Water Tanker", contactPerson: "Sandeep Kale", phone: "98211 30004", gstin: "27AADPH9921A1Z1", contractEnd: "2027-09-30", monthlyRetainer: 18000, status: "Active" },
];
