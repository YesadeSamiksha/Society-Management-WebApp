export interface ComplaintItem {
  id: string;
  ticketNo: string;
  flatNumber: string;
  residentName: string;
  category: "Plumbing" | "Electrical" | "Lift" | "Security" | "Housekeeping";
  subject: string;
  priority: "High" | "Medium" | "Low";
  assignedTo: string;
  createdAt: string;
  status: "Open" | "In Progress" | "Resolved";
  description: string;
}

export interface VisitorItem {
  id: string;
  name: string;
  phone: string;
  flatNumber: string;
  purpose: "Guest" | "Delivery" | "Cab" | "Service";
  vehicleNo: string;
  entryTime: string;
  exitTime: string;
  status: "Inside" | "Checked Out";
}

export interface ParkingSlotItem {
  id: string;
  slotCode: string;
  zone: "Basement 1" | "Stilt Wing A" | "Stilt Wing B" | "Open Visitor";
  vehicleType: "4-Wheeler" | "2-Wheeler";
  flatNumber: string;
  vehicleNumber: string;
  status: "Allocated" | "Available";
}

export interface FacilityBookingItem {
  id: string;
  facility: "Clubhouse Hall" | "Terrace Lawn" | "Badminton Court" | "Guest Suite";
  flatNumber: string;
  residentName: string;
  date: string;
  slot: string;
  fee: number;
  status: "Approved" | "Pending" | "Cancelled";
}

export interface AssetItem {
  id: string;
  assetCode: string;
  name: string;
  category: "Elevator" | "DG Set" | "Water Pump" | "CCTV" | "Solar";
  location: string;
  purchaseDate: string;
  nextServiceDate: string;
  value: number;
  status: "Operational" | "Service Due";
}

export interface InventoryItem {
  id: string;
  sku: string;
  name: string;
  category: "Electrical" | "Plumbing" | "Cleaning" | "Safety";
  quantity: number;
  unit: string;
  reorderLevel: number;
  status: "In Stock" | "Low Stock";
}

export interface AttendanceItem {
  id: string;
  empCode: string;
  name: string;
  department: string;
  date: string;
  checkIn: string;
  checkOut: string;
  status: "Present" | "Late" | "Absent";
}

export interface NoticeItem {
  id: string;
  title: string;
  category: "General" | "Maintenance" | "AGM" | "Emergency";
  publishedAt: string;
  publishedBy: string;
  pinned: boolean;
  summary: string;
}

export interface MeetingItem {
  id: string;
  title: string;
  type: "AGM" | "SGM" | "Managing Committee";
  date: string;
  venue: string;
  quorumRequired: number;
  status: "Scheduled" | "Completed";
}

export interface DocumentItem {
  id: string;
  name: string;
  category: "Bye-Laws" | "AGM Minutes" | "Audit Report" | "NOC / Forms";
  uploadedAt: string;
  size: string;
  visibility: "All Residents" | "Committee Only";
}

export interface UserRoleItem {
  id: string;
  name: string;
  email: string;
  role: "Super Admin" | "Treasurer" | "Accountant" | "Manager" | "Gate Security";
  lastActive: string;
  status: "Active" | "Invited";
}

export interface AuditLogItem {
  id: string;
  timestamp: string;
  actor: string;
  action: string;
  module: string;
  details: string;
}

export const INITIAL_COMPLAINTS: ComplaintItem[] = [
  { id: "cmp-1", ticketNo: "CMP-2026-104", flatNumber: "A-402", residentName: "Vikram Joshi", category: "Plumbing", subject: "Water seepage near utility shaft", priority: "High", assignedTo: "Mahesh Pawar", createdAt: "2026-12-24", status: "In Progress", description: "Noticeable dampness on the utility balcony ceiling pipe joint." },
  { id: "cmp-2", ticketNo: "CMP-2026-105", flatNumber: "B-201", residentName: "Anil Gokhale", category: "Electrical", subject: "Basement corridor LED flickering", priority: "Medium", assignedTo: "Mahesh Pawar", createdAt: "2026-12-25", status: "Open", description: "Two ceiling fixtures near B-wing lift lobby are flickering." },
  { id: "cmp-3", ticketNo: "CMP-2026-106", flatNumber: "C-502", residentName: "Neha Kapoor", category: "Housekeeping", subject: "Wet waste bin lid broken", priority: "Low", assignedTo: "Lakshmi Devi", createdAt: "2026-12-20", status: "Resolved", description: "Replaced bin lid on 5th floor garbage chute area." },
];

export const INITIAL_VISITORS: VisitorItem[] = [
  { id: "vis-1", name: "Siddharth Rao", phone: "98330 44110", flatNumber: "A-402", purpose: "Guest", vehicleNo: "MH-43-BX-4910", entryTime: "10:15 AM", exitTime: "—", status: "Inside" },
  { id: "vis-2", name: "BlueDart Courier", phone: "98330 44111", flatNumber: "B-304", purpose: "Delivery", vehicleNo: "MH-43-AE-1102", entryTime: "11:05 AM", exitTime: "11:18 AM", status: "Checked Out" },
  { id: "vis-3", name: "Urban Company Electrician", phone: "98330 44112", flatNumber: "D-204", purpose: "Service", vehicleNo: "—", entryTime: "12:30 PM", exitTime: "—", status: "Inside" },
];

export const INITIAL_PARKING: ParkingSlotItem[] = [
  { id: "pk-1", slotCode: "B1-01", zone: "Basement 1", vehicleType: "4-Wheeler", flatNumber: "A-101", vehicleNumber: "MH-43-CD-8821", status: "Allocated" },
  { id: "pk-2", slotCode: "B1-02", zone: "Basement 1", vehicleType: "4-Wheeler", flatNumber: "A-402", vehicleNumber: "MH-43-EF-2044", status: "Allocated" },
  { id: "pk-3", slotCode: "SA-05", zone: "Stilt Wing A", vehicleType: "2-Wheeler", flatNumber: "A-102", vehicleNumber: "MH-43-GH-9910", status: "Allocated" },
  { id: "pk-4", slotCode: "SB-09", zone: "Stilt Wing B", vehicleType: "4-Wheeler", flatNumber: "—", vehicleNumber: "—", status: "Available" },
];

export const INITIAL_FACILITIES: FacilityBookingItem[] = [
  { id: "fb-1", facility: "Clubhouse Hall", flatNumber: "C-202", residentName: "Neha Kapoor", date: "2026-12-28", slot: "06:00 PM – 10:00 PM", fee: 3500, status: "Approved" },
  { id: "fb-2", facility: "Badminton Court", flatNumber: "A-402", residentName: "Vikram Joshi", date: "2026-12-27", slot: "07:00 AM – 08:00 AM", fee: 200, status: "Approved" },
  { id: "fb-3", facility: "Guest Suite", flatNumber: "D-204", residentName: "Sanjay Bansal", date: "2027-01-03", slot: "Full Day", fee: 1500, status: "Pending" },
];

export const INITIAL_ASSETS: AssetItem[] = [
  { id: "as-1", assetCode: "AST-LIFT-A", name: "Kone Passenger Elevator (Wing A)", category: "Elevator", location: "Wing A Core", purchaseDate: "2018-04-10", nextServiceDate: "2027-01-15", value: 1850000, status: "Operational" },
  { id: "as-2", assetCode: "AST-DG-01", name: "Kirloskar 125 kVA DG Set", category: "DG Set", location: "Utility Yard", purchaseDate: "2018-05-01", nextServiceDate: "2026-12-30", value: 920000, status: "Service Due" },
  { id: "as-3", assetCode: "AST-SOL-01", name: "Rooftop Solar Net-Meter Array (25 kW)", category: "Solar", location: "Terrace", purchaseDate: "2023-02-12", nextServiceDate: "2027-03-10", value: 1240000, status: "Operational" },
];

export const INITIAL_INVENTORY: InventoryItem[] = [
  { id: "inv-1", sku: "EL-LED-18", name: "18W LED Tube Lights", category: "Electrical", quantity: 24, unit: "Nos", reorderLevel: 10, status: "In Stock" },
  { id: "inv-2", sku: "CL-DIS-05", name: "Floor Disinfectant (5L Can)", category: "Cleaning", quantity: 4, unit: "Cans", reorderLevel: 6, status: "Low Stock" },
  { id: "inv-3", sku: "PL-VAL-01", name: "1-inch Brass Gate Valve", category: "Plumbing", quantity: 8, unit: "Nos", reorderLevel: 4, status: "In Stock" },
];

export const INITIAL_ATTENDANCE: AttendanceItem[] = [
  { id: "att-1", empCode: "EMP-01", name: "Ramesh Patil", department: "Office", date: "2026-12-27", checkIn: "09:02 AM", checkOut: "06:05 PM", status: "Present" },
  { id: "att-2", empCode: "EMP-02", name: "Ganesh Shinde", department: "Security", date: "2026-12-27", checkIn: "06:58 AM", checkOut: "03:00 PM", status: "Present" },
  { id: "att-3", empCode: "EMP-03", name: "Mahesh Pawar", department: "Maintenance", date: "2026-12-27", checkIn: "09:24 AM", checkOut: "—", status: "Late" },
  { id: "att-4", empCode: "EMP-05", name: "Kiran Jadhav", department: "Security", date: "2026-12-27", checkIn: "—", checkOut: "—", status: "Absent" },
];

export const INITIAL_NOTICES: NoticeItem[] = [
  { id: "not-1", title: "Quarterly Overhead Water Tank Cleaning — 30 Dec 2026", category: "Maintenance", publishedAt: "2026-12-24", publishedBy: "Hon. Secretary", pinned: true, summary: "Water supply will be paused between 10:00 AM and 3:00 PM for Wing A & B tank sanitization." },
  { id: "not-2", title: "Special General Body Meeting (SGM) for Solar Roof Expansion", category: "AGM", publishedAt: "2026-12-20", publishedBy: "Managing Committee", pinned: false, summary: "All members are requested to attend on Sunday, 11 Jan 2027 at 10:30 AM in the Clubhouse Hall." },
  { id: "not-3", title: "New Year Eve Parking & Visitor Guidelines", category: "General", publishedAt: "2026-12-26", publishedBy: "Security Committee", pinned: false, summary: "Guest vehicles must be pre-registered at the main gate; no overnight parking in fire lanes." },
];

export const INITIAL_MEETINGS: MeetingItem[] = [
  { id: "mt-1", title: "Special General Body Meeting — Solar & EV Charging", type: "SGM", date: "2027-01-11", venue: "Clubhouse Hall", quorumRequired: 32, status: "Scheduled" },
  { id: "mt-2", title: "Monthly Managing Committee Meeting — Dec 2026", type: "Managing Committee", date: "2026-12-15", venue: "Society Office", quorumRequired: 5, status: "Completed" },
];

export const INITIAL_DOCUMENTS: DocumentItem[] = [
  { id: "doc-1", name: "Maharashtra Co-op Society Model Bye-Laws (Adopted).pdf", category: "Bye-Laws", uploadedAt: "2024-09-12", size: "1.8 MB", visibility: "All Residents" },
  { id: "doc-2", name: "Audited Financial Statements FY 2025-26.pdf", category: "Audit Report", uploadedAt: "2026-08-28", size: "2.4 MB", visibility: "All Residents" },
  { id: "doc-3", name: "AGM Minutes — 14 Sep 2026.pdf", category: "AGM Minutes", uploadedAt: "2026-09-20", size: "640 KB", visibility: "All Residents" },
];

export const INITIAL_USERS: UserRoleItem[] = [
  { id: "usr-1", name: "Arvind Kulkarni", email: "secretary@greenfieldresidency.example.in", role: "Super Admin", lastActive: "2026-12-27 13:10", status: "Active" },
  { id: "usr-2", name: "Sunita Deshpande", email: "treasurer@greenfieldresidency.example.in", role: "Treasurer", lastActive: "2026-12-27 11:45", status: "Active" },
  { id: "usr-3", name: "Ramesh Patil", email: "manager@greenfieldresidency.example.in", role: "Manager", lastActive: "2026-12-27 10:20", status: "Active" },
  { id: "usr-4", name: "Main Gate Terminal", email: "gate1@greenfieldresidency.example.in", role: "Gate Security", lastActive: "2026-12-27 13:35", status: "Active" },
];

export const INITIAL_AUDIT_LOGS: AuditLogItem[] = [
  { id: "al-1", timestamp: "2026-12-27 12:40", actor: "Arvind Kulkarni", action: "BILL_GENERATED", module: "Billing", details: "Generated 96 maintenance bills for Dec 2026 (Demo)" },
  { id: "al-2", timestamp: "2026-12-27 11:15", actor: "Sunita Deshpande", action: "CREDIT_APPROVED", module: "Dues & Credits", details: "Approved ₹1,310 advance credit on Flat A-402 (Demo)" },
  { id: "al-3", timestamp: "2026-12-26 17:05", actor: "Ramesh Patil", action: "NOTICE_PUBLISHED", module: "Communication", details: "Published Quarterly Water Tank Cleaning notice" },
];
