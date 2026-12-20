# Test plan: creating one real account

**State: carried out by hand on 2026-12-20 with one real student account.** The account was created from the website
without a password, the user chose a password through the e-mail from Firebase, and the first login worked. Afterwards
`check-users` found 4 users in both systems, all matching. A real **staff** account was
created later on the same day: the person chose a password and logged in, and `check-users` found 5 users in both
systems.

The plan stays here for the next time. Every run creates **one real Firebase account** and sends **one real e-mail**.
Firebase has no "undo", so it is only done after explicit approval.

## What only a real test can prove

1. Firebase accepts an account **without a password** from our server while public sign-up is switched off.
2. The "choose a password" e-mail really arrives, also for an account that never had a password. Firebase answers
   "OK" even for an unknown address, so its answer alone proves nothing.
3. The new user can log in and sees the right module.

## Before you start

- [ ] A **real mailbox that you own** and that no CampusConnect user has. With Gmail you can add a word after a plus
      sign: mail for `yourname+student1@gmail.com` arrives in `yourname@gmail.com`. Never use an invented address: the
      link for the password could reach a stranger.
- [ ] Firebase Console → Authentication → Settings → User actions: **Enable create (sign-up)** is off.
- [ ] Firebase Console → Authentication → Templates → **Password reset**: read the text that the user will get. You
      may change the subject to something like "Choose your CampusConnect password".
- [ ] `.venv\Scripts\python.exe -m flask --app run.py check-users` says "Both systems match."

## Steps

| # | Do this | Expected |
|---|---|---|
| 1 | Log in as the admin, open **Users → Create user** | The form has no password field; the role list has only Student and Staff |
| 2 | Enter a name, your test address and the role **Student**, click **Create user** | A question shows the address |
| 3 | Check the address carefully, then confirm | "Account created" |
| 4 | Open the mailbox (also the spam folder) | One e-mail from Firebase |
| 5 | Open the link and choose a password | Firebase says that the password was changed |
| 6 | In a **private window**, log in with the new account | The Student dashboard opens, without complaints |
| 7 | In the private window, open `/admin/users` | "Only administrators can use this page." |
| 8 | As the admin, open **Users** | The new user is listed as Student, Active |
| 9 | Try to create the same address again | "A user with this e-mail already exists." |
| 10 | Run `check-users` again | One user more in both systems, "Both systems match." |

Never write the password down here or send it to anybody.

## If something goes wrong

| What you see | What to do |
|---|---|
| No e-mail after a few minutes | Check the spam folder, then click **Send the e-mail again** once. The server allows this once per minute |
| The link has expired | The same button, or in the Firebase Console: Authentication → Users → ⋮ → Reset password |
| "An unfinished login may be left in Firebase" | Run `check-users`. It names the account to delete in the Firebase Console |
| "Your account is not registered in CampusConnect" | Stop and run `check-users` |

## Afterwards

The test account is a real account. Either keep it as a second student for demonstrations, or have it removed from
**both** systems. Removing is not part of the website and needs its own approval.
