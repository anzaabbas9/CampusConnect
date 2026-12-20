# Test plan: changing real users

**State: carried out on 2026-12-20 with the real database and real Firebase. All four parts passed** (see
[Results](#results-2026-12-20)). Creating a **staff** account and deactivating a staff member who has
assigned complaints were tested later on the same day (see the end of the results).

The plan stays here for the next time, so its check boxes are empty.

These tests change **real** records and one **real** Firebase account, so they are only done after explicit approval.
Every change can be taken back on the same page.

## Which account to use

Use only the **test student** that was created for [user-creation-test-plan.md](user-creation-test-plan.md). It has no
complaints yet. Below it is called "the test account".

- Do **not** submit a complaint with it and do **not** assign a complaint to it before part B is finished. After that its
  role could never be changed again, because the history stays.
- Do not change the other real users. Part D only looks at them.

## Before you start

- [ ] `.venv\Scripts\python.exe -m flask --app run.py check-users` says "Both systems match."
- [ ] You know the password of the test account. Never write it down here.
- [ ] The admin is logged in, in a normal window. The test account uses a **private window**.

## A. Name

| # | Do this | Expected |
|---|---|---|
| 1 | **Users → Edit** next to the test account | The name and role are shown; the e-mail cannot be changed |
| 2 | Empty the name, click **Save changes** | "Please enter the name." Nothing is saved |
| 3 | Change the name, save, reload the page | "The changes were saved." The new name is still there |
| 4 | Change the name back and save | The old name is back |

## B. Role

| # | Do this | Expected |
|---|---|---|
| 5 | Choose the role **Staff** | The department list appears. There is no "Admin" in the role list |
| 6 | Save without a department | "Please choose a department." |
| 7 | Choose a department, save, click **Cancel** in the question | Nothing is changed |
| 8 | Save again and confirm | Role Staff, with the department |
| 9 | In the private window, log in with the test account | The **Staff** dashboard opens, without complaints |
| 10 | As the admin, change the role back to **Student** and confirm | Role Student, no department |
| 11 | In the private window, reload the page | The staff page is refused; after a new login the **Student** dashboard opens |

## C. Deactivate and activate

| # | Do this | Expected |
|---|---|---|
| 12 | Keep the test account logged in. As the admin click **Deactivate account**, then **Cancel** | Nothing is changed |
| 13 | Click **Deactivate account** again and confirm | "The account is now inactive." |
| 14 | In the private window, reload the page | The login page opens |
| 15 | Try to log in with the correct password | The login is refused |
| 16 | Run `check-users` | A note that this user is disabled; no problem |
| 17 | As the admin click **Activate account** and confirm | "The account is now active." |
| 18 | In the private window, log in with the **old** password | The Student dashboard opens |

## D. Only look, do not confirm

| # | Do this | Expected |
|---|---|---|
| 19 | Open the page of an **admin** | "Admin accounts can only be viewed here." No form and no buttons |
| 20 | Open a student who has complaints | The role list is locked, with the reason |
| 21 | Open a staff member with an assigned complaint that is not closed | A red warning with the right number |
| 22 | There, click **Deactivate account**, read the question, click **Cancel** | The question contains the same number. Nothing is changed |

## Afterwards

- [ ] The test account has its old name, is a **Student** and is **Active**.
- [ ] `check-users` says "Both systems match." without a note.
- [ ] Write the date and the result at the top of this file and in [admin-module.md](admin-module.md), Section 10.

## Results (2026-12-20)

| Test | Result | Evidence |
|---|---|---|
| 1. Name (part A) | **Passed** | An empty name was refused without a request. The new name was in PostgreSQL and on the Users page, then the old name was restored |
| 2. Role (part B) | **Passed** | Student → Staff → Student, saved at 11:55 and 12:03. As Staff, the student and admin pages were refused (`403`). After the change back, the staff page was refused even without a new login. As Student, the staff and admin pages were refused |
| 3. Deactivate and activate (part C) | **Passed** | Deactivated at 12:10: Firebase showed the account as disabled, a reload led to the login page, and the login was refused with "This account has been disabled. Please contact the university help desk." Activated at 12:13: the login worked again with the old password |
| 4. Only look (part D) | **Passed** | The admin page had no form and no buttons. The role of a student with 2 complaints was locked. The warning for a staff member showed the right number (1), and after **Cancel** no request was sent |

- **Who did what:** the buttons on the admin pages were clicked by a script in the browser of the logged-in admin. The
  logins with the test account were done by hand. Each real change was approved before it was made.
- **Afterwards:** the test account has its old name, is a Student and is Active. All 7 tables were identical to before the
  first test, and `check-users` found 4 users in both systems, all matching, without a note.

**Tested later on the same day** (real Firebase and the real database):

- Creating a real **staff** account: passed. The person chose a password and logged in.
- Deactivating a **staff member who has assigned complaints**, and activating the account again: passed. The complaint
  stayed assigned, and nothing was written to PostgreSQL. A login with the deactivated account was not tried.

## If something goes wrong

| What you see | What to do |
|---|---|
| "nothing was changed" | Wait a moment and try again |
| "it is not known whether the account was changed" | Reload the page. It shows the real state |
| "This user has no Firebase account" | Stop and run `check-users` |
| The page cannot activate the account again | Firebase Console: Authentication → Users → ⋮ → Enable account |
