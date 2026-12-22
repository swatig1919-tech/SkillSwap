
import sqlite3

DATABASE_NAME = "skillswap.db"


def get_db_connection():

    connection = sqlite3.connect(DATABASE_NAME)
    connection.row_factory = sqlite3.Row

    return connection


def create_tables():

    connection = get_db_connection()

    # Users table
    connection.execute("""
        CREATE TABLE IF NOT EXISTS users (

            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL,
            email TEXT NOT NULL UNIQUE,
            password TEXT NOT NULL,
            teach TEXT NOT NULL,
            learn TEXT NOT NULL,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP

        )
    """)

    # Connection requests table
    connection.execute("""
        CREATE TABLE IF NOT EXISTS connection_requests (

            id INTEGER PRIMARY KEY AUTOINCREMENT,
            sender_id INTEGER NOT NULL,
            receiver_id INTEGER NOT NULL,
            message TEXT,
            status TEXT DEFAULT 'pending',
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,

            FOREIGN KEY (sender_id) REFERENCES users(id),
            FOREIGN KEY (receiver_id) REFERENCES users(id),

            UNIQUE(sender_id, receiver_id),

            CHECK(status IN ('pending', 'accepted', 'rejected'))

        )
    """)

    # Notifications table
    connection.execute("""
        CREATE TABLE IF NOT EXISTS notifications (

            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER NOT NULL,
            message TEXT NOT NULL,
            is_read INTEGER DEFAULT 0,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,

            FOREIGN KEY (user_id) REFERENCES users(id)

        )
    """)

    # Messages table
    connection.execute("""
        CREATE TABLE IF NOT EXISTS messages (

            id INTEGER PRIMARY KEY AUTOINCREMENT,
            sender_id INTEGER NOT NULL,
            receiver_id INTEGER NOT NULL,
            message TEXT NOT NULL,
            is_read INTEGER DEFAULT 0,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,

            FOREIGN KEY (sender_id) REFERENCES users(id),
            FOREIGN KEY (receiver_id) REFERENCES users(id)

        )
    """)

    # Learning sessions table
    connection.execute("""
        CREATE TABLE IF NOT EXISTS learning_sessions (

            id INTEGER PRIMARY KEY AUTOINCREMENT,

            sender_id INTEGER NOT NULL,
            receiver_id INTEGER NOT NULL,

            skill TEXT NOT NULL,
            session_date TEXT NOT NULL,
            session_time TEXT NOT NULL,

            notes TEXT,
            meet_link TEXT,

            status TEXT DEFAULT 'pending'
                CHECK(status IN ('pending', 'accepted', 'rejected')),

            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,

            FOREIGN KEY(sender_id) REFERENCES users(id),
            FOREIGN KEY(receiver_id) REFERENCES users(id)

        )
    """)

    # Teacher ratings table
    connection.execute("""
        CREATE TABLE IF NOT EXISTS teacher_ratings (

            id INTEGER PRIMARY KEY AUTOINCREMENT,

            session_id INTEGER NOT NULL UNIQUE,
            teacher_id INTEGER NOT NULL,
            student_id INTEGER NOT NULL,

            rating INTEGER NOT NULL
                CHECK(rating BETWEEN 1 AND 5),

            review TEXT,

            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,

            FOREIGN KEY(session_id)
                REFERENCES learning_sessions(id),

            FOREIGN KEY(teacher_id)
                REFERENCES users(id),

            FOREIGN KEY(student_id)
                REFERENCES users(id)

        )
    """)

    # Daily learning activities for streak tracking
    connection.execute("""
        CREATE TABLE IF NOT EXISTS learning_activities (

            id INTEGER PRIMARY KEY AUTOINCREMENT,

            user_id INTEGER NOT NULL,
            activity_date TEXT NOT NULL,

            activity_type TEXT NOT NULL
                CHECK(activity_type IN ('learning', 'session')),

            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,

            FOREIGN KEY(user_id)
                REFERENCES users(id),

            UNIQUE(user_id, activity_date, activity_type)

        )
    """)

    # Check connection_requests columns
    columns = connection.execute(
        "PRAGMA table_info(connection_requests)"
    ).fetchall()

    column_names = [column["name"] for column in columns]

    if "message" not in column_names:

        connection.execute("""
            ALTER TABLE connection_requests
            ADD COLUMN message TEXT
        """)

    # Check learning_sessions columns
    session_columns = connection.execute(
        "PRAGMA table_info(learning_sessions)"
    ).fetchall()

    session_column_names = [
        column["name"] for column in session_columns
    ]

    # Add Google Meet link to existing databases
    if "meet_link" not in session_column_names:

        connection.execute("""
            ALTER TABLE learning_sessions
            ADD COLUMN meet_link TEXT
        """)

    # Add completed field to existing databases
    if "completed" not in session_column_names:

        connection.execute("""
            ALTER TABLE learning_sessions
            ADD COLUMN completed INTEGER DEFAULT 0
        """)

    connection.commit()
    connection.close()


if __name__ == "__main__":

    create_tables()

    print("SkillSwap database created successfully!")
