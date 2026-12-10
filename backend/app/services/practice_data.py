"""Deterministic practice databases (SQLite) for learning SQL.

Each builder fills a fresh database with data designed to exercise specific
topics: NULLs, many-to-many links, a self-referencing hierarchy, rows with no
match on the other side of a join, time series for window functions, and so on.
Data is generated from a fixed seed, so every user gets identical answers.
"""
import random
import sqlite3
from datetime import date, timedelta

FIRST = ['Aarav', 'Maya', 'Liam', 'Sofia', 'Noah', 'Priya', 'Ethan', 'Zara', 'Lucas', 'Isha',
         'Mateo', 'Nora', 'Arjun', 'Emma', 'Omar', 'Leila', 'Kai', 'Anika', 'Diego', 'Ruth',
         'Ravi', 'Chloe', 'Sam', 'Tara', 'Victor', 'Hana', 'Felix', 'Meera', 'Jonas', 'Alice']
LAST = ['Sharma', 'Nguyen', 'Garcia', 'Patel', 'Kim', 'Okafor', 'Rossi', 'Haddad', 'Silva', 'Chen',
        'Novak', 'Reyes', 'Singh', 'Walker', 'Ahmed', 'Larsen', 'Costa', 'Ivanov', 'Mehta', 'Brown']
CITIES = ['New York', 'Austin', 'Chicago', 'Seattle', 'Boston', 'Denver']


def _name(rng, used):
    while True:
        n = f'{rng.choice(FIRST)} {rng.choice(LAST)}'
        if n not in used:
            used.add(n)
            return n


def _d(d):
    return d.isoformat()


def _run(path, schema, fill):
    con = sqlite3.connect(path)
    try:
        # The AI sees only the schema, so it cannot know whether a value is stored
        # as 'DEBIT' or 'debit'. Case-insensitive text keeps either one working.
        con.executescript(schema.replace(' TEXT', ' TEXT COLLATE NOCASE'))
        fill(con, random.Random(42))
        con.commit()
    finally:
        con.close()


# ──────────────────────────── HR / Company ────────────────────────────
HR_SCHEMA = """
CREATE TABLE departments (dept_id INTEGER PRIMARY KEY, dept_name TEXT NOT NULL, location TEXT, budget REAL);
CREATE TABLE employees (
  emp_id INTEGER PRIMARY KEY, first_name TEXT NOT NULL, last_name TEXT NOT NULL, email TEXT UNIQUE,
  hire_date TEXT NOT NULL, job_title TEXT, salary REAL NOT NULL, commission REAL,
  dept_id INTEGER REFERENCES departments(dept_id), manager_id INTEGER REFERENCES employees(emp_id));
CREATE TABLE projects (project_id INTEGER PRIMARY KEY, project_name TEXT NOT NULL, start_date TEXT,
  end_date TEXT, budget REAL, dept_id INTEGER REFERENCES departments(dept_id));
CREATE TABLE assignments (emp_id INTEGER REFERENCES employees(emp_id), project_id INTEGER REFERENCES projects(project_id),
  role TEXT, hours REAL, PRIMARY KEY (emp_id, project_id));
CREATE TABLE salary_history (history_id INTEGER PRIMARY KEY, emp_id INTEGER REFERENCES employees(emp_id),
  effective_date TEXT, salary REAL);
"""


def _fill_hr(con, rng):
    depts = [(1, 'Engineering', 'Seattle', 2400000), (2, 'Sales', 'New York', 1500000),
             (3, 'Marketing', 'Austin', 900000), (4, 'Finance', 'Chicago', 700000),
             (5, 'Human Resources', 'Boston', 450000), (6, 'Support', 'Denver', 600000),
             (7, 'Legal', 'Boston', 380000)]            # Legal has no employees
    con.executemany('INSERT INTO departments VALUES (?,?,?,?)', depts)
    titles = {1: ['Software Engineer', 'Senior Engineer', 'QA Engineer', 'DevOps Engineer'],
              2: ['Account Executive', 'Sales Representative', 'Sales Analyst'],
              3: ['Marketing Specialist', 'Content Strategist', 'SEO Analyst'],
              4: ['Accountant', 'Financial Analyst', 'Payroll Specialist'],
              5: ['HR Generalist', 'Recruiter', 'Benefits Coordinator'],
              6: ['Support Agent', 'Support Lead', 'Customer Success Manager']}
    pay = {1: (82000, 150000), 2: (48000, 90000), 3: (52000, 88000), 4: (58000, 98000),
           5: (50000, 82000), 6: (40000, 70000)}
    used, emps, eid = set(), [], 1

    def add(dept, title, salary, mgr, hired):
        nonlocal eid
        name = _name(rng, used)
        first, last = name.split()
        comm = round(rng.uniform(0.03, 0.15), 2) if dept == 2 and 'Manager' not in title else None
        emps.append((eid, first, last, f'{first}.{last}.{eid}@acme.example'.lower(), _d(hired),
                     title, salary, comm, dept, mgr))
        eid += 1
        return eid - 1

    ceo = add(None, 'CEO', 240000, None, date(2014, 3, 1))
    heads = {}
    for d in range(1, 7):
        heads[d] = add(d, f'Head of {depts[d - 1][1]}', rng.randint(130000, 175000), ceo,
                       date(2014, 6, 1) + timedelta(days=rng.randint(0, 900)))
    per = {1: 9, 2: 6, 3: 4, 4: 4, 5: 3, 6: 5}
    for d, n in per.items():
        for _ in range(n):
            lo, hi = pay[d]
            add(d, rng.choice(titles[d]), round(rng.randint(lo, hi), -2), heads[d],
                date(2016, 1, 1) + timedelta(days=rng.randint(0, 3000)))
    # new hires not yet placed in a department (NULL dept) reporting to the CEO
    for _ in range(2):
        add(None, 'Intern', 32000, ceo, date(2025, 6, 1) + timedelta(days=rng.randint(0, 60)))
    con.executemany('INSERT INTO employees VALUES (?,?,?,?,?,?,?,?,?,?)', emps)

    projects = [(1, 'Platform Rewrite', '2023-01-10', None, 800000, 1), (2, 'Mobile App', '2023-06-01', '2024-09-30', 450000, 1),
                (3, 'Q4 Sales Push', '2024-09-01', '2024-12-31', 120000, 2), (4, 'Brand Refresh', '2024-02-01', '2024-08-15', 200000, 3),
                (5, 'Audit Automation', '2024-03-01', None, 150000, 4), (6, 'Hiring Portal', '2024-05-01', '2025-01-31', 90000, 5),
                (7, 'Help Center 2.0', '2024-07-01', None, 110000, 6), (8, 'Data Warehouse', '2022-11-01', '2024-06-30', 520000, 1),
                (9, 'Partner Program', '2025-01-15', None, 170000, 2), (10, 'Compliance Review', '2025-02-01', None, 60000, None)]
    con.executemany('INSERT INTO projects VALUES (?,?,?,?,?,?)', projects)
    seen = set()
    for pid, _n, _s, _e, _b, d in projects:
        pool = [e[0] for e in emps if d is None or e[8] == d] or [e[0] for e in emps]
        for e in rng.sample(pool, min(len(pool), rng.randint(3, 8))):
            if (e, pid) not in seen:
                seen.add((e, pid))
                con.execute('INSERT INTO assignments VALUES (?,?,?,?)',
                            (e, pid, rng.choice(['Lead', 'Contributor', 'Reviewer']),
                             round(rng.uniform(40, 600), 1)))
    hid = 1
    for e in emps:
        sal = e[6]
        steps = rng.randint(1, 3)
        for k in range(steps, 0, -1):
            past = round(sal / (1.06 ** k), -2)
            con.execute('INSERT INTO salary_history VALUES (?,?,?,?)',
                        (hid, e[0], _d(date(2025, 1, 1) - timedelta(days=365 * k)), past))
            hid += 1
        con.execute('INSERT INTO salary_history VALUES (?,?,?,?)', (hid, e[0], '2025-01-01', sal))
        hid += 1


# ──────────────────────────── University ────────────────────────────
UNI_SCHEMA = """
CREATE TABLE departments (dept_id INTEGER PRIMARY KEY, name TEXT NOT NULL, building TEXT);
CREATE TABLE instructors (instructor_id INTEGER PRIMARY KEY, name TEXT NOT NULL, dept_id INTEGER REFERENCES departments(dept_id), salary REAL, hire_year INTEGER);
CREATE TABLE students (student_id INTEGER PRIMARY KEY, name TEXT NOT NULL, major_dept_id INTEGER REFERENCES departments(dept_id),
  enroll_year INTEGER, gpa REAL, email TEXT);
CREATE TABLE courses (course_id INTEGER PRIMARY KEY, code TEXT UNIQUE, title TEXT NOT NULL, credits INTEGER,
  dept_id INTEGER REFERENCES departments(dept_id), instructor_id INTEGER REFERENCES instructors(instructor_id));
CREATE TABLE prerequisites (course_id INTEGER REFERENCES courses(course_id), prereq_id INTEGER REFERENCES courses(course_id), PRIMARY KEY (course_id, prereq_id));
CREATE TABLE enrollments (enrollment_id INTEGER PRIMARY KEY, student_id INTEGER REFERENCES students(student_id),
  course_id INTEGER REFERENCES courses(course_id), semester TEXT, score REAL, grade TEXT);
"""


def _grade(score):
    if score is None:
        return None
    return 'A' if score >= 90 else 'B' if score >= 80 else 'C' if score >= 70 else 'D' if score >= 60 else 'F'


def _fill_uni(con, rng):
    depts = [(1, 'Computer Science', 'Turing Hall'), (2, 'Mathematics', 'Euler Hall'), (3, 'Physics', 'Curie Hall'),
             (4, 'Business', 'Drucker Hall'), (5, 'Biology', 'Darwin Hall'), (6, 'Philosophy', 'Plato Hall')]
    con.executemany('INSERT INTO departments VALUES (?,?,?)', depts)
    used = set()
    ins = [(i, 'Dr. ' + _name(rng, used), ((i - 1) % 6) + 1, rng.randint(70, 150) * 1000, rng.randint(2000, 2022))
           for i in range(1, 19)]
    con.executemany('INSERT INTO instructors VALUES (?,?,?,?,?)', ins)
    catalog = [('CS101', 'Intro to Programming', 1), ('CS201', 'Data Structures', 1), ('CS301', 'Databases', 1),
               ('CS401', 'Machine Learning', 1), ('MA101', 'Calculus I', 2), ('MA201', 'Linear Algebra', 2),
               ('MA301', 'Probability', 2), ('PH101', 'Mechanics', 3), ('PH201', 'Electromagnetism', 3),
               ('BU101', 'Principles of Management', 4), ('BU201', 'Accounting', 4), ('BU301', 'Marketing', 4),
               ('BI101', 'Cell Biology', 5), ('BI201', 'Genetics', 5), ('PL101', 'Logic', 6), ('PL201', 'Ethics', 6),
               ('CS501', 'Quantum Computing (Seminar)', 1)]   # nobody enrols in the seminar
    courses = []
    for i, (code, title, d) in enumerate(catalog, 1):
        pool = [x[0] for x in ins if x[2] == d]
        courses.append((i, code, title, rng.choice([3, 3, 4]), d, rng.choice(pool)))
    con.executemany('INSERT INTO courses VALUES (?,?,?,?,?,?)', courses)
    cid = {c[1]: c[0] for c in courses}
    pre = [('CS201', 'CS101'), ('CS301', 'CS201'), ('CS401', 'CS301'), ('CS401', 'MA201'), ('MA201', 'MA101'),
           ('MA301', 'MA101'), ('PH201', 'PH101'), ('PH201', 'MA101'), ('BU301', 'BU101'), ('BI201', 'BI101'),
           ('PL201', 'PL101'), ('CS501', 'CS401')]
    con.executemany('INSERT INTO prerequisites VALUES (?,?)', [(cid[a], cid[b]) for a, b in pre])

    students = []
    for i in range(1, 81):
        gpa = None if i > 74 else round(rng.uniform(2.0, 4.0), 2)     # first-years have no GPA yet
        n = _name(rng, used)
        students.append((i, n, rng.randint(1, 6), 2025 if i > 74 else rng.randint(2021, 2024), gpa,
                         f'{n.lower().replace(" ", ".")}@uni.example'))
    con.executemany('INSERT INTO students VALUES (?,?,?,?,?,?)', students)
    sems = ['Fall 2023', 'Spring 2024', 'Fall 2024', 'Spring 2025', 'Fall 2025']
    eid = 1
    cids = [c[0] for c in courses if c[1] != 'CS501']
    for s in students[:-6]:                                          # last 6 students never enrol
        for sem in sems[: rng.randint(2, 5)]:
            for c in rng.sample(cids, rng.randint(2, 4)):
                score = None if sem == 'Fall 2025' else round(min(100, max(35, rng.gauss(76, 12))), 1)
                con.execute('INSERT INTO enrollments VALUES (?,?,?,?,?,?)',
                            (eid, s[0], c, sem, score, _grade(score)))
                eid += 1


# ──────────────────────────── Movies ────────────────────────────
MOV_SCHEMA = """
CREATE TABLE directors (director_id INTEGER PRIMARY KEY, name TEXT NOT NULL, country TEXT, birth_year INTEGER);
CREATE TABLE movies (movie_id INTEGER PRIMARY KEY, title TEXT NOT NULL, release_year INTEGER, genre TEXT,
  runtime_min INTEGER, budget REAL, revenue REAL, director_id INTEGER REFERENCES directors(director_id));
CREATE TABLE actors (actor_id INTEGER PRIMARY KEY, name TEXT NOT NULL, birth_year INTEGER, nationality TEXT);
CREATE TABLE movie_cast (movie_id INTEGER REFERENCES movies(movie_id), actor_id INTEGER REFERENCES actors(actor_id),
  character_name TEXT, billing_order INTEGER, PRIMARY KEY (movie_id, actor_id));
CREATE TABLE reviews (review_id INTEGER PRIMARY KEY, movie_id INTEGER REFERENCES movies(movie_id), reviewer TEXT,
  rating INTEGER CHECK (rating BETWEEN 1 AND 10), review_date TEXT, comment TEXT);
"""


def _fill_movies(con, rng):
    countries = ['USA', 'UK', 'India', 'France', 'Japan', 'Brazil', 'Korea', 'Spain']
    used = set()
    directors = [(i, _name(rng, used), rng.choice(countries), rng.randint(1955, 1990)) for i in range(1, 13)]
    con.executemany('INSERT INTO directors VALUES (?,?,?,?)', directors)
    actors = [(i, _name(rng, used), rng.randint(1950, 2003), rng.choice(countries)) for i in range(1, 41)]
    con.executemany('INSERT INTO actors VALUES (?,?,?,?)', actors)
    adj = ['Silent', 'Crimson', 'Last', 'Hidden', 'Electric', 'Midnight', 'Broken', 'Golden', 'Distant', 'Wild']
    noun = ['Harbor', 'Echo', 'Horizon', 'Garden', 'Signal', 'Kingdom', 'Letters', 'Engine', 'Orchard', 'Tide']
    genres = ['Drama', 'Comedy', 'Thriller', 'Sci-Fi', 'Romance', 'Action', 'Documentary']
    pairs = [(a, n) for a in adj for n in noun]
    rng.shuffle(pairs)
    movies = []
    for i in range(1, 51):
        a, n = pairs[i]
        budget = round(rng.uniform(2, 180)) * 1_000_000
        revenue = round(budget * rng.choice([0.3, 0.6, 1.1, 1.8, 2.6, 4.0, 6.5]) * rng.uniform(0.8, 1.2), -5)
        movies.append((i, f'The {a} {n}', rng.randint(1998, 2024), rng.choice(genres), rng.randint(82, 175),
                       budget, revenue, rng.randint(1, 12)))
    movies.append((51, 'Untitled Project', None, None, None, None, None, None))   # NULL-heavy row
    con.executemany('INSERT INTO movies VALUES (?,?,?,?,?,?,?,?)', movies)
    chars = ['Detective', 'Mentor', 'Rival', 'Captain', 'Stranger', 'Doctor', 'Journalist', 'Heir', 'Pilot', 'Thief']
    for m in movies[:-1]:
        for order, a in enumerate(rng.sample(actors, rng.randint(3, 6)), 1):
            con.execute('INSERT INTO movie_cast VALUES (?,?,?,?)', (m[0], a[0], rng.choice(chars), order))
    comments = ['Brilliant', 'Overlong but moving', 'Forgettable', 'A must-watch', 'Great cast', 'Uneven pacing', None]
    reviewers = ['cinephile_jo', 'reel_talks', 'popcorn_pat', 'critic_kim', 'nightowl', 'frame_by_frame']
    rid = 1
    for m in movies[:-1]:
        if m[0] % 9 == 0:
            continue                                                  # some movies have no reviews
        for _ in range(rng.randint(2, 9)):
            con.execute('INSERT INTO reviews VALUES (?,?,?,?,?,?)',
                        (rid, m[0], rng.choice(reviewers), min(10, max(1, round(rng.gauss(6.8, 2)))),
                         _d(date(2019, 1, 1) + timedelta(days=rng.randint(0, 2200))), rng.choice(comments)))
            rid += 1


# ──────────────────────────── Banking ────────────────────────────
BANK_SCHEMA = """
CREATE TABLE customers (customer_id INTEGER PRIMARY KEY, name TEXT NOT NULL, city TEXT, joined_date TEXT, segment TEXT);
CREATE TABLE accounts (account_id INTEGER PRIMARY KEY, customer_id INTEGER REFERENCES customers(customer_id),
  account_type TEXT, opened_date TEXT, status TEXT, opening_balance REAL);
CREATE TABLE transactions (txn_id INTEGER PRIMARY KEY, account_id INTEGER REFERENCES accounts(account_id),
  txn_date TEXT NOT NULL, txn_type TEXT CHECK (txn_type IN ('CREDIT','DEBIT')), amount REAL NOT NULL,
  category TEXT, merchant TEXT);
CREATE TABLE loans (loan_id INTEGER PRIMARY KEY, customer_id INTEGER REFERENCES customers(customer_id),
  principal REAL, interest_rate REAL, term_months INTEGER, status TEXT, start_date TEXT);
"""


def _fill_bank(con, rng):
    used = set()
    customers = [(i, _name(rng, used), rng.choice(CITIES), _d(date(2018, 1, 1) + timedelta(days=rng.randint(0, 2400))),
                  rng.choice(['Retail', 'Retail', 'Premium', 'Business'])) for i in range(1, 31)]
    con.executemany('INSERT INTO customers VALUES (?,?,?,?,?)', customers)
    accounts, aid = [], 1
    for c in customers:
        for t in rng.sample(['Checking', 'Savings', 'Credit Card'], rng.randint(1, 3)):
            accounts.append((aid, c[0], t, c[3], 'CLOSED' if rng.random() < 0.08 else 'ACTIVE',
                             round(rng.uniform(200, 9000), 2)))
            aid += 1
    con.executemany('INSERT INTO accounts VALUES (?,?,?,?,?,?)', accounts)
    cats = {'Groceries': ['FreshMart', 'GreenGrocer', 'DailyBasket'], 'Dining': ['Bean There', 'Spice Route', 'Noodle House'],
            'Transport': ['MetroPass', 'RideNow', 'FuelUp'], 'Utilities': ['CityPower', 'AquaCo', 'NetLink'],
            'Shopping': ['MegaMall', 'ShopEase', 'GadgetHub'], 'Entertainment': ['StreamBox', 'CineMax']}
    tid, start = 1, date(2025, 1, 1)
    for a in accounts:
        if a[4] == 'CLOSED':
            n = rng.randint(5, 15)
        else:
            n = rng.randint(30, 70)
        for _ in range(n):
            day = start + timedelta(days=rng.randint(0, 364))
            if rng.random() < 0.2:
                con.execute('INSERT INTO transactions VALUES (?,?,?,?,?,?,?)',
                            (tid, a[0], _d(day), 'CREDIT', round(rng.choice([1800, 2500, 3200, 4500]) * rng.uniform(0.9, 1.1), 2),
                             'Salary', 'Employer Payroll'))
            else:
                cat = rng.choice(list(cats))
                con.execute('INSERT INTO transactions VALUES (?,?,?,?,?,?,?)',
                            (tid, a[0], _d(day), 'DEBIT', round(rng.uniform(4, 320), 2), cat, rng.choice(cats[cat])))
            tid += 1
    loans = [(i, rng.choice(customers)[0], rng.randint(5, 80) * 1000, round(rng.uniform(4.5, 11.5), 2),
              rng.choice([12, 24, 36, 60]), rng.choice(['ACTIVE', 'ACTIVE', 'PAID', 'DEFAULTED']),
              _d(date(2022, 1, 1) + timedelta(days=rng.randint(0, 1200)))) for i in range(1, 16)]
    con.executemany('INSERT INTO loans VALUES (?,?,?,?,?,?,?)', loans)


BUILDERS = {
    'hr': (HR_SCHEMA, _fill_hr),
    'university': (UNI_SCHEMA, _fill_uni),
    'movies': (MOV_SCHEMA, _fill_movies),
    'bank': (BANK_SCHEMA, _fill_bank),
}


def build(key: str, path: str) -> None:
    schema, fill = BUILDERS[key]
    _run(path, schema, fill)
