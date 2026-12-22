# StudySerenity

A web-based student wellbeing companion: mood and sleep tracking, a stress self-check,
mood-based calming suggestions, breathing exercises and a helpline directory.

**Stack:** Python, Flask, SQLite (built-in `sqlite3`), Bootstrap 5, Chart.js.

## Run it (Windows PowerShell)

```
cd StudySerenity
python -m venv venv
venv\Scripts\Activate.ps1
pip install -r requirements.txt
python app.py
```

Open http://127.0.0.1:5001

The database file `studyserenity.db` is created automatically on first run and filled with
30+ suggestions and the verified national helplines.

**The first account you register becomes the admin** (it unlocks the Admin page).

## Run the tests

```
python test_app.py
```

72 checks cover registration, login, privacy between users, mood CRUD, the recommendation
rules, the stress score, helplines and the admin panel. Tests use a temporary database.

## Features

| Module | What it does |
|---|---|
| Authentication | Register, log in, log out. Passwords are hashed. Sessions keep you logged in |
| Mood tracker | Add, view, edit and delete daily mood (1 to 5), sleep hours and a note |
| Dashboard | Weekly averages and a mood-vs-sleep chart |
| Recommendations | Rule-based calming ideas matched to mood, sleep and stress, with Helpful / Not for me feedback |
| Stress check | 4-question Perceived Stress Scale, scored 0 to 16 |
| Relax | Animated box-breathing guide and other quick exercises |
| Helplines | Filterable directory. Tele-MANAS and KIRAN verified on 21 Nov 2026 |
| Admin | Add or remove helplines and suggestions |

## Safety notes

* Not a medical service and not a diagnosis. The disclaimer appears in the footer of every page.
* A helpline strip appears on every page.
* Three low check-ins in a row, or a "Very low" mood, show a gentle prompt to reach out.
* Re-check helpline numbers on official sites before any real use.
