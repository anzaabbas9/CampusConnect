/*
 * app/static/js/student-sample-data.js
 *
 * =====================================================================
 *   SAMPLE DATA - FOR FRONTEND PREVIEW ONLY. NOT REAL COMPLAINTS.
 * =====================================================================
 *
 * Purpose: Fake complaints so the Student Module pages can be seen and
 * tested before the database tables and the complaints API exist.
 *
 * - This file is loaded ONLY when USE_SAMPLE_DATA = True in
 *   app/routes/student.py. Real pages never load it.
 * - Nothing here is stored in PostgreSQL.
 * - The field names match the JSON the real API is expected to return
 *   (see "API CONTRACT" in student-common.js), so switching to real data
 *   needs no page changes.
 * - Categories and departments follow the seeded database structure
 *   (flask --app run.py seed-initial-data). Dates are UTC, like the API.
 */

window.STUDENT_SAMPLE_DATA = Object.freeze({
  isSample: true,

  // ---- Lookup list (same structure as the seeded categories table) ----
  // Each category belongs to one department. The department is shown with
  // the name, e.g. "Other (Hostel Management)". Ids here are sample ids.
  categories: [
    { id: 1, name: "Lab equipment issue", department_id: 1, department: "Computer Science" },
    { id: 2, name: "Software or internet issue", department_id: 1, department: "Computer Science" },
    { id: 3, name: "Classroom issue", department_id: 1, department: "Computer Science" },
    { id: 4, name: "Other", department_id: 1, department: "Computer Science" },
    { id: 5, name: "Student ID card", department_id: 2, department: "Administration" },
    { id: 6, name: "General administration", department_id: 2, department: "Administration" },
    { id: 7, name: "Classroom or facility issue", department_id: 2, department: "Administration" },
    { id: 8, name: "Other", department_id: 2, department: "Administration" },
    { id: 9, name: "Fee payment issue", department_id: 3, department: "Accounts & Finance" },
    { id: 10, name: "Fee voucher issue", department_id: 3, department: "Accounts & Finance" },
    { id: 11, name: "Scholarship issue", department_id: 3, department: "Accounts & Finance" },
    { id: 12, name: "Other", department_id: 3, department: "Accounts & Finance" },
    { id: 13, name: "Result issue", department_id: 4, department: "Examination Office" },
    { id: 14, name: "Date sheet issue", department_id: 4, department: "Examination Office" },
    { id: 15, name: "Registration issue", department_id: 4, department: "Examination Office" },
    { id: 16, name: "Transcript or certificate issue", department_id: 4, department: "Examination Office" },
    { id: 17, name: "Other", department_id: 4, department: "Examination Office" },
    { id: 18, name: "Room maintenance", department_id: 5, department: "Hostel Management" },
    { id: 19, name: "Electricity or water", department_id: 5, department: "Hostel Management" },
    { id: 20, name: "Hostel facilities", department_id: 5, department: "Hostel Management" },
    { id: 21, name: "Other", department_id: 5, department: "Hostel Management" }
  ],

  // In workflow order. The detail page uses this order for its progress bar.
  statuses: ["Open", "In Progress", "Resolved", "Closed"],

  // ---- Complaints of the (sample) logged-in student ----
  complaints: [
    {
      id: 1007,
      title: "Projector not working in Room B-204",
      description: "The projector in Room B-204 does not turn on. Lectures for the Database Systems course have been affected for two days.",
      category_id: 7,
      category: "Classroom or facility issue",
      department: "Administration",
      status: "Open",
      assigned_to: null,
      created_at: "2026-11-21T09:15:00Z",
      updated_at: "2026-11-21T09:15:00Z",
      updates: [
        { id: 1, created_at: "2026-11-21T09:15:00Z", author_name: "Sample Student", author_role: "Student",
          note: "Complaint submitted.", old_status: null, new_status: "Open" }
      ]
    },
    {
      id: 1006,
      title: "Hostel room window lock is broken",
      description: "The window lock in Hostel Block C, Room 112 is broken and the window cannot be closed properly at night.",
      category_id: 18,
      category: "Room maintenance",
      department: "Hostel Management",
      status: "In Progress",
      assigned_to: "Sample Staff (Hostel Management)",
      created_at: "2026-11-18T20:40:00Z",
      updated_at: "2026-11-20T11:05:00Z",
      updates: [
        { id: 2, created_at: "2026-11-18T20:40:00Z", author_name: "Sample Student", author_role: "Student",
          note: "Complaint submitted.", old_status: null, new_status: "Open" },
        { id: 3, created_at: "2026-11-19T10:00:00Z", author_name: "Sample Staff", author_role: "Staff",
          note: "Complaint assigned to the hostel maintenance team.", old_status: "Open", new_status: "In Progress" },
        { id: 4, created_at: "2026-11-20T11:05:00Z", author_name: "Sample Staff", author_role: "Staff",
          note: "Replacement lock ordered. A technician will visit once it arrives.", old_status: null, new_status: null }
      ]
    },
    {
      id: 1005,
      title: "Campus Wi-Fi disconnects every few minutes",
      description: "In the library second floor, the campus Wi-Fi disconnects every 5 to 10 minutes. This happens on both my laptop and my phone.",
      category_id: 2,
      category: "Software or internet issue",
      department: "Computer Science",
      status: "Resolved",
      assigned_to: "Sample Staff (Computer Science)",
      created_at: "2026-11-10T14:22:00Z",
      updated_at: "2026-11-14T16:30:00Z",
      updates: [
        { id: 5, created_at: "2026-11-10T14:22:00Z", author_name: "Sample Student", author_role: "Student",
          note: "Complaint submitted.", old_status: null, new_status: "Open" },
        { id: 6, created_at: "2026-11-11T09:10:00Z", author_name: "Sample Staff", author_role: "Staff",
          note: "We are checking the access points on the library second floor.", old_status: "Open", new_status: "In Progress" },
        { id: 7, created_at: "2026-11-14T16:30:00Z", author_name: "Sample Staff", author_role: "Staff",
          note: "A faulty access point was replaced. Please let us know if the problem continues.", old_status: "In Progress", new_status: "Resolved" }
      ]
    },
    {
      id: 1004,
      title: "Semester fee payment not showing on portal",
      description: "I paid my semester fee through the bank on 1 November but the student portal still shows the fee as unpaid.",
      category_id: 9,
      category: "Fee payment issue",
      department: "Accounts & Finance",
      status: "Closed",
      assigned_to: "Sample Staff (Accounts & Finance)",
      created_at: "2026-11-03T08:50:00Z",
      updated_at: "2026-11-07T12:00:00Z",
      updates: [
        { id: 8, created_at: "2026-11-03T08:50:00Z", author_name: "Sample Student", author_role: "Student",
          note: "Complaint submitted.", old_status: null, new_status: "Open" },
        { id: 9, created_at: "2026-11-04T10:30:00Z", author_name: "Sample Staff", author_role: "Staff",
          note: "Please share the bank receipt number so we can match the payment.", old_status: "Open", new_status: "In Progress" },
        { id: 10, created_at: "2026-11-06T15:45:00Z", author_name: "Sample Staff", author_role: "Staff",
          note: "Payment found and updated on the portal.", old_status: "In Progress", new_status: "Resolved" },
        { id: 11, created_at: "2026-11-07T12:00:00Z", author_name: "Sample Staff", author_role: "Staff",
          note: "No further issues reported. Complaint closed.", old_status: "Resolved", new_status: "Closed" }
      ]
    },
    {
      id: 1003,
      title: "Mid-term result missing for one course",
      description: "My mid-term result for Operating Systems is missing on the results page, while all other courses are shown.",
      category_id: 13,
      category: "Result issue",
      department: "Examination Office",
      status: "In Progress",
      assigned_to: "Sample Staff (Examination Office)",
      created_at: "2026-10-28T11:00:00Z",
      updated_at: "2026-10-30T09:20:00Z",
      updates: [
        { id: 12, created_at: "2026-10-28T11:00:00Z", author_name: "Sample Student", author_role: "Student",
          note: "Complaint submitted.", old_status: null, new_status: "Open" },
        { id: 13, created_at: "2026-10-30T09:20:00Z", author_name: "Sample Staff", author_role: "Staff",
          note: "We have asked the course instructor to upload the missing result.", old_status: "Open", new_status: "In Progress" }
      ]
    },
    {
      id: 1002,
      title: "Lab computers missing required software",
      description: "Computers in Lab 3 do not have PostgreSQL installed, which is needed for our DBMS lab sessions.",
      category_id: 2,
      category: "Software or internet issue",
      department: "Computer Science",
      status: "Open",
      assigned_to: null,
      created_at: "2026-10-25T13:35:00Z",
      updated_at: "2026-10-25T13:35:00Z",
      updates: [
        { id: 14, created_at: "2026-10-25T13:35:00Z", author_name: "Sample Student", author_role: "Student",
          note: "Complaint submitted.", old_status: null, new_status: "Open" }
      ]
    }
  ]
});
