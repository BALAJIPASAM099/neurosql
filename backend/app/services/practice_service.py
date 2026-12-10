"""Practice labs: private, resettable SQLite databases for learning SQL.

Every user gets their own copy of each lab (instance/practice/user_<id>/), so
running DELETE or DROP while experimenting never affects anyone else - and a
Reset button rebuilds the original data.
"""
import os
import sqlite3
from typing import Any, Dict, List, Optional

from flask import current_app

from app import db
from app.models import DatabaseConnection
from app.services import practice_data

PREFIX = 'Practice · '

LABS: Dict[str, Dict[str, Any]] = {
    'hr': {
        'title': 'HR & Company',
        'blurb': 'Employees, departments, projects and salary history - with a manager hierarchy, '
                 'NULL values and a department nobody works in.',
        'topics': [
            ('SELECT, WHERE & ORDER BY', ['List all employees in the Engineering department ordered by salary, highest first',
                                         'Show the 5 most recently hired employees']),
            ('Filtering: LIKE, IN, BETWEEN', ['Find employees whose job title contains "Analyst"',
                                             'Employees hired between 2020-01-01 and 2022-12-31']),
            ('NULL handling & COALESCE', ['List employees who have no department assigned',
                                         'Show each employee\'s total pay as salary plus commission, treating a missing commission as 0']),
            ('Aggregates & GROUP BY', ['Average salary and headcount for each department',
                                      'How many employees does each job title have?']),
            ('HAVING', ['Which departments have more than 5 employees?',
                       'Departments whose average salary is above 80000']),
            ('INNER JOIN', ['Show each employee with their department name and location',
                           'List projects with the name of the department that owns them']),
            ('LEFT JOIN & finding gaps', ['Which departments have no employees?',
                                         'Which employees are not assigned to any project?']),
            ('Self join (hierarchy)', ['Show each employee next to their manager\'s name',
                                      'Who are the direct reports of the CEO?']),
            ('Many-to-many joins', ['Total hours each employee has logged across all projects',
                                   'List every project with the names of the people assigned to it']),
            ('Subqueries', ['Employees earning more than the company average salary',
                           'Employees who earn more than the average of their own department']),
            ('EXISTS / NOT EXISTS', ['Employees who manage at least one other employee',
                                    'Departments that have no ongoing project (end date is empty)']),
            ('CASE expressions', ['Label each employee as Junior, Mid or Senior based on salary under 60000, under 100000, or higher',
                                 'Count how many employees fall into each salary band']),
            ('Date functions', ['How many years has each employee worked at the company?',
                               'Number of hires per year']),
            ('Window functions', ['Rank employees by salary within each department',
                                 'Show each employee\'s salary and the difference from their department average']),
            ('CTEs & recursion', ['Using a recursive query, list the full management chain under the CEO with each level',
                                 'Use a CTE to find departments whose total salary cost exceeds their budget share of 1,000,000']),
            ('UNION / INTERSECT / EXCEPT', ['List the IDs of employees on project 1 but not on project 2',
                                           'Combine the names of all employees and all department heads into one list']),
            ('INSERT, UPDATE, DELETE', ['Give everyone in Support a 5 percent raise',
                                       'Delete the interns with no department']),
        ],
    },
    'university': {
        'title': 'University',
        'blurb': 'Students, courses, instructors and grades - many-to-many enrollments, '
                 'prerequisites, in-progress (NULL) grades and students who never enrolled.',
        'topics': [
            ('SELECT, DISTINCT & LIMIT', ['List the distinct semesters in the enrollments table',
                                         'Show the 10 students with the highest GPA']),
            ('Filtering & NULLs', ['Which students have no GPA recorded yet?',
                                  'Show enrollments from Fall 2025 that have no score yet']),
            ('Aggregates & GROUP BY', ['Average score per course',
                                      'How many students are in each major?']),
            ('HAVING', ['Courses with an average score below 70',
                       'Students who have taken more than 10 courses']),
            ('INNER JOIN (3+ tables)', ['Show each student, the courses they took and the grade they got',
                                       'List courses with their instructor and department name']),
            ('LEFT JOIN & anti-joins', ['Which students have never enrolled in any course?',
                                       'Which courses have no enrollments at all?']),
            ('Self join', ['List each course with the code of its prerequisite',
                          'Find courses that require two or more prerequisites']),
            ('Subqueries', ['Students whose GPA is above the average GPA',
                           'Instructors who earn more than the average instructor salary']),
            ('Correlated subqueries', ['For each student, their highest score in any course',
                                      'Courses where a student\'s score is below that course\'s average']),
            ('EXISTS / "for all" queries', ['Students who have taken every CS course (code starting with CS) that has enrollments',
                                           'Students who took a course taught by an instructor from a different department']),
            ('CASE & grading', ['Count of A, B, C, D and F grades overall',
                               'Show each student\'s average score and a pass or fail label (pass at 60 or above)']),
            ('Window functions', ['Rank students by average score within each major',
                                 'Show each student\'s score in each course and their previous semester\'s score using LAG']),
            ('Top-N per group', ['The top 3 scoring students in each course',
                                'The best course (highest average score) in each department']),
            ('CTEs', ['Use a CTE to compute each student\'s average score, then list those above 85',
                     'Compute credits earned per student with a CTE, counting only courses scored 60 or above']),
            ('Set operations', ['Students who took Databases but not Machine Learning',
                               'Instructor names and student names combined into one list']),
            ('INSERT, UPDATE, DELETE', ['Add a new student named Test Student in Computer Science, enrolled in 2025',
                                       'Update the grade letter for scores of 90 or above to A+']),
        ],
    },
    'movies': {
        'title': 'Movies & Reviews',
        'blurb': 'Films, directors, actors, casts and viewer reviews - great for many-to-many joins, '
                 'ratings analysis and string matching.',
        'topics': [
            ('SELECT & ORDER BY', ['List the 10 longest movies with their runtime',
                                  'Show movies released after 2015 sorted by title']),
            ('Filtering & LIKE', ['Find movies with "Garden" in the title',
                                 'Show Sci-Fi or Thriller movies released between 2005 and 2015']),
            ('NULL handling', ['Which movies are missing a release year or genre?',
                              'Average budget per genre ignoring movies with unknown budget']),
            ('Aggregates & GROUP BY', ['Number of movies per genre',
                                      'Total revenue per director']),
            ('HAVING', ['Genres with more than 5 movies',
                       'Directors whose movies have earned more than 500 million in total']),
            ('INNER JOIN', ['Show every movie with its director\'s name and country',
                           'List movies together with all their actors in billing order']),
            ('Many-to-many', ['Which actors have appeared in the most movies?',
                             'Find pairs of actors who appeared in the same movie more than once']),
            ('LEFT JOIN & gaps', ['Which movies have no reviews?',
                                 'Which actors have not appeared in any movie?']),
            ('Calculated columns', ['Profit and return on investment for each movie, most profitable first',
                                   'Movies that lost money (revenue below budget)']),
            ('Subqueries', ['Movies with a runtime above the average runtime',
                           'Directors who have made a movie with revenue above the overall average']),
            ('CASE expressions', ['Classify each movie as Short, Standard or Epic by runtime under 100, under 140, or longer',
                                 'Label reviews as Negative, Mixed or Positive by rating']),
            ('Window functions', ['Rank movies by revenue within each genre',
                                 'Show each review with a running average rating for its movie ordered by date']),
            ('Top-N per group', ['The highest rated movie in each genre (minimum 3 reviews)',
                                'The top 2 most profitable movies for each director']),
            ('CTEs', ['Use a CTE for average rating per movie, then list the top 10',
                     'Average rating by release decade using a CTE']),
            ('Dates & strings', ['Number of reviews per year',
                                'Show each actor\'s name in upper case with their age based on birth year 2025']),
            ('INSERT, UPDATE, DELETE', ['Add a new director named Test Director from Canada',
                                       'Delete all reviews with a rating of 1']),
        ],
    },
    'bank': {
        'title': 'Banking & Transactions',
        'blurb': 'Customers, accounts, a year of transactions and loans - built for running totals, '
                 'monthly trends, LAG/LEAD and date logic.',
        'topics': [
            ('SELECT & filtering', ['Show the 20 largest transactions in 2025',
                                   'List all closed accounts with their owner']),
            ('Aggregates & GROUP BY', ['Total spending per category',
                                      'Number of transactions per account type']),
            ('HAVING', ['Accounts with more than 50 transactions',
                       'Merchants where total spending exceeds 1000']),
            ('INNER JOIN', ['Show each transaction with the customer name and account type',
                           'Total loan principal per customer city']),
            ('LEFT JOIN & gaps', ['Which customers have no loans?',
                                 'Which accounts had no transactions in December 2025?']),
            ('Subqueries', ['Customers whose total debit spending is above the average across customers',
                           'Transactions larger than the average transaction of their category']),
            ('CASE & conditional aggregation', ['For each account, total credits and total debits in separate columns',
                                               'Net cash flow (credits minus debits) per customer']),
            ('Date functions', ['Total spending per month in 2025',
                               'Spending on weekends versus weekdays']),
            ('Window: running totals', ['Running balance for account 1 ordered by date, starting from its opening balance',
                                       'Cumulative spending per month across the year']),
            ('Window: LAG / LEAD', ['Month-over-month change in total spending',
                                   'For each transaction, the number of days since the account\'s previous transaction']),
            ('Window: ranking & NTILE', ['Rank customers by total spending',
                                        'Split customers into four spending quartiles with NTILE']),
            ('Top-N per group', ['The 3 largest purchases in each category',
                                'The top merchant by spending in each month']),
            ('CTEs', ['Use a CTE to compute monthly totals, then show months above the yearly monthly average',
                     'Customers with both a Savings account and an active loan, using CTEs']),
            ('Set operations', ['Customers with a Checking account but no Credit Card',
                               'Customers who have both a Savings account and a loan']),
            ('Data quality', ['Find potential duplicate transactions (same account, date and amount)',
                             'Accounts whose total debits exceed total credits plus opening balance']),
            ('INSERT, UPDATE, DELETE', ['Mark all accounts with no transactions as DORMANT',
                                       'Delete transactions older than 2025-02-01 for closed accounts']),
        ],
    },
}

TOPIC_SUMMARY = ['SELECT & filtering', 'Aggregates & GROUP BY', 'HAVING', 'JOINs (inner, left, self, many-to-many)',
                 'Subqueries & EXISTS', 'CASE', 'NULL handling', 'Dates & strings', 'Window functions',
                 'CTEs & recursion', 'Set operations', 'INSERT / UPDATE / DELETE']


def lab_path(user_id: int, key: str) -> str:
    folder = os.path.join(current_app.instance_path, 'practice', f'user_{int(user_id)}')
    os.makedirs(folder, exist_ok=True)
    return os.path.abspath(os.path.join(folder, f'{key}.db'))


def practice_root(user_id: int) -> str:
    return os.path.abspath(os.path.join(current_app.instance_path, 'practice', f'user_{int(user_id)}'))


def connection_name(key: str) -> str:
    return f'{PREFIX}{LABS[key]["title"]} (SQLite)'


def _table_counts(path: str) -> List[Dict[str, Any]]:
    con = sqlite3.connect(path)
    try:
        names = [r[0] for r in con.execute(
            "SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%' ORDER BY name")]
        return [{'table': n, 'rows': con.execute(f'SELECT COUNT(*) FROM "{n}"').fetchone()[0]} for n in names]
    finally:
        con.close()


def ensure_lab(user, key: str, reset: bool = False) -> DatabaseConnection:
    """Create (or rebuild, with ``reset``) the user's copy and its connection."""
    if key not in LABS:
        raise KeyError(key)
    path = lab_path(user.id, key)
    if reset or not os.path.exists(path):
        if os.path.exists(path):
            os.remove(path)
        practice_data.build(key, path)

    name = connection_name(key)
    conn = DatabaseConnection.query.filter_by(user_id=user.id, name=name).first()
    if conn is None:
        conn = DatabaseConnection(user_id=user.id, name=name, db_type='sqlite', host='', port=0,
                                  database=path, username='', password='', is_active=False)
        db.session.add(conn)
    else:
        conn.database = path
    db.session.commit()
    return conn


def describe_labs(user) -> List[Dict[str, Any]]:
    out = []
    for key, lab in LABS.items():
        path = lab_path(user.id, key)
        added = os.path.exists(path) and DatabaseConnection.query.filter_by(
            user_id=user.id, name=connection_name(key)).first() is not None
        out.append({
            'key': key, 'title': lab['title'], 'blurb': lab['blurb'], 'added': added,
            'tables': _table_counts(path) if added else [],
            'topics': [{'topic': t, 'questions': q} for t, q in lab['topics']],
        })
    return out


def find_lab_key(user_id: int, database_path: str) -> Optional[str]:
    root = practice_root(user_id)
    norm = os.path.normcase(os.path.realpath(database_path))
    for key in LABS:
        if norm == os.path.normcase(os.path.realpath(os.path.join(root, f'{key}.db'))):
            return key
    return None
