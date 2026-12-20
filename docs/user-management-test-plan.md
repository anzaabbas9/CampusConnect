# Test plan: changing real users

**State: not carried out yet (2026-12-20).** Editing users, changing roles and activating accounts have only been tested
with temporary data and a **simulated** Firebase (see [admin-module.md](admin-module.md), Section 10).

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

## If something goes wrong

| What you see | What to do |
|---|---|
| "nothing was changed" | Wait a moment and try again |
| "it is not known whether the account was changed" | Reload the page. It shows the real state |
| "This user has no Firebase account" | Stop and run `check-users` |
| The page cannot activate the account again | Firebase Console: Authentication → Users → ⋮ → Enable account |
