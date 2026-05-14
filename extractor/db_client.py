import psycopg2
import os

def get_connection():
    return psycopg2.connect(
        host=os.getenv('POSTGRES_HOST'),
        port=os.getenv('POSTGRES_PORT'),
        dbname=os.getenv('POSTGRES_DB'),
        user=os.getenv('POSTGRES_USER'),
        password=os.getenv('POSTGRES_PASSWORD')
    )

def create_tables():
    conn = get_connection()
    cur = conn.cursor()
    
    cur.execute("""
        CREATE TABLE IF NOT EXISTS repositories (
            id          SERIAL PRIMARY KEY,
            full_name   VARCHAR(255) UNIQUE NOT NULL,
            name        VARCHAR(255) NOT NULL,
            owner       VARCHAR(255) NOT NULL,
            description TEXT,
            private     BOOLEAN DEFAULT FALSE,
            url         VARCHAR(500)
        );
    """)

    cur.execute("""
        CREATE TABLE IF NOT EXISTS issues (
            id          SERIAL PRIMARY KEY,
            github_id   BIGINT UNIQUE NOT NULL,
            repo_id     INTEGER REFERENCES repositories(id),
            number      INTEGER NOT NULL,
            title       TEXT,
            state       VARCHAR(50),
            author      VARCHAR(255),
            created_at  TIMESTAMP,
            updated_at  TIMESTAMP,
            closed_at   TIMESTAMP
        );
    """)

    cur.execute("""
        CREATE TABLE IF NOT EXISTS commits (
            id           SERIAL PRIMARY KEY,
            sha          VARCHAR(40) UNIQUE NOT NULL,
            repo_id      INTEGER REFERENCES repositories(id),
            message      TEXT,
            author       VARCHAR(255),
            author_email VARCHAR(255),
            committed_at TIMESTAMP
        );
    """)

    cur.execute("""
        CREATE TABLE IF NOT EXISTS extraction_log (
            id              SERIAL PRIMARY KEY,
            repo_id         INTEGER REFERENCES repositories(id) UNIQUE,
            last_extraction TIMESTAMP,
            status          VARCHAR(50),
            updated_at      TIMESTAMP DEFAULT NOW()
        );
    """)


    conn.commit()
    cur.close()
    conn.close()
    print("Tablas creadas/verificadas ✅")

def upsert_repository(repo_data):
    conn = get_connection()
    cur = conn.cursor()

    cur.execute("""
        INSERT INTO repositories (full_name, name, owner, description, private, url)
        VALUES (%(full_name)s, %(name)s, %(owner)s, %(description)s, %(private)s, %(url)s)
        ON CONFLICT (full_name) DO UPDATE SET
            description = EXCLUDED.description,
            private     = EXCLUDED.private,
            url         = EXCLUDED.url
        RETURNING id;
    """, repo_data)

    repo_id = cur.fetchone()[0]
    conn.commit()
    cur.close()
    conn.close()
    return repo_id

def upsert_issues(repo_id, issues):
    if not issues:
        return
        
    conn = get_connection()
    cur = conn.cursor()

    for issue in issues:
        cur.execute("""
            INSERT INTO issues 
                (github_id, repo_id, number, title, state, author, created_at, updated_at, closed_at)
            VALUES 
                (%(github_id)s, %(repo_id)s, %(number)s, %(title)s, %(state)s, %(author)s, 
                 %(created_at)s, %(updated_at)s, %(closed_at)s)
            ON CONFLICT (github_id) DO UPDATE SET
                state      = EXCLUDED.state,
                updated_at = EXCLUDED.updated_at,
                closed_at  = EXCLUDED.closed_at;
        """, {**issue, 'repo_id': repo_id})

    conn.commit()
    cur.close()
    conn.close()
    print(f"  → {len(issues)} issues guardados ✅")

def upsert_commits(repo_id, commits):
    if not commits:
        return
        
    conn = get_connection()
    cur = conn.cursor()

    for commit in commits:
        cur.execute("""
            INSERT INTO commits 
                (sha, repo_id, message, author, author_email, committed_at)
            VALUES 
                (%(sha)s, %(repo_id)s, %(message)s, %(author)s, %(author_email)s, %(committed_at)s)
            ON CONFLICT (sha) DO NOTHING;
        """, {**commit, 'repo_id': repo_id})

    conn.commit()
    cur.close()
    conn.close()
    print(f"  → {len(commits)} commits guardados ✅")

def generate_report():
    conn = get_connection()
    cur = conn.cursor()

    cur.execute("""
        SELECT 
            r.full_name,
            COUNT(DISTINCT i.id) as total_issues,
            COUNT(DISTINCT c.id) as total_commits
        FROM repositories r
        LEFT JOIN issues  i ON i.repo_id = r.id
        LEFT JOIN commits c ON c.repo_id = r.id
        GROUP BY r.full_name
        ORDER BY r.full_name;
    """)

    rows = cur.fetchall()
    cur.close()
    conn.close()
    return rows

def get_current_counts(repo_full_name):
    try:
        conn = get_connection()
        cur = conn.cursor()

        cur.execute("""
            SELECT 
                COUNT(DISTINCT i.id) as total_issues,
                COUNT(DISTINCT c.id) as total_commits
            FROM repositories r
            LEFT JOIN issues  i ON i.repo_id = r.id
            LEFT JOIN commits c ON c.repo_id = r.id
            WHERE r.full_name = %s
            GROUP BY r.full_name;
        """, (repo_full_name,))

        row = cur.fetchone()
        cur.close()
        conn.close()

        if row:
            return row[0], row[1]
        return 0, 0
    except:
        return 0, 0
    
def get_last_extraction(repo_id):
    try:
        conn = get_connection()
        cur = conn.cursor()
        
        # Verificar si hay datos reales en la DB para este repo
        cur.execute("""
            SELECT 
                (SELECT COUNT(*) FROM issues WHERE repo_id = %s) +
                (SELECT COUNT(*) FROM commits WHERE repo_id = %s) as total_data
        """, (repo_id, repo_id))
        total_data = cur.fetchone()[0]
        
        # Si no hay datos en la DB, hacer extracción total sin importar el log
        if total_data == 0:
            cur.close()
            conn.close()
            return None
        
        # Si hay datos, usar la última fecha del log
        cur.execute("""
            SELECT last_extraction FROM extraction_log
            WHERE repo_id = %s
            ORDER BY updated_at DESC
            LIMIT 1;
        """, (repo_id,))
        row = cur.fetchone()
        cur.close()
        conn.close()
        return row[0].isoformat() if row else None
    except:
        return None

def save_extraction_log(repo_id, status):
    try:
        conn = get_connection()
        cur = conn.cursor()
        cur.execute("""
            INSERT INTO extraction_log (repo_id, last_extraction, status)
            VALUES (%s, NOW(), %s)
            ON CONFLICT DO NOTHING;
        """, (repo_id, status))
        conn.commit()
        cur.close()
        conn.close()
    except Exception as e:
        print(f"Error guardando log: {e}")

def save_extraction_progress(repo_id, last_date):
    """Guarda el progreso después de cada lote"""
    try:
        conn = get_connection()
        cur = conn.cursor()
        cur.execute("""
            INSERT INTO extraction_log (repo_id, last_extraction, status)
            VALUES (%s, %s, 'in_progress')
            ON CONFLICT (repo_id) DO UPDATE SET
                last_extraction = EXCLUDED.last_extraction,
                status = 'in_progress',
                updated_at = NOW();
        """, (repo_id, last_date))
        conn.commit()
        cur.close()
        conn.close()
    except Exception as e:
        print(f"Error guardando progreso: {e}")