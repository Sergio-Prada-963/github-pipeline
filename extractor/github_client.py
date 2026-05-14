from github import Github, GithubException
import os
import time
from datetime import datetime

def get_github_client():
    token = os.getenv('GITHUB_TOKEN')
    return Github(token, retry=3)

def wait_for_rate_limit(client):
    rate_limit = client.get_rate_limit()
    remaining = rate_limit.core.remaining
    reset_time = rate_limit.core.reset

    print(f"  → Rate limit: {remaining} peticiones restantes")

    if remaining < 50:
        wait_seconds = (reset_time - datetime.utcnow()).total_seconds() + 30
        if wait_seconds > 0:
            minutes = int(wait_seconds / 60)
            print(f"  ⚠️  Límite alcanzado, esperando {minutes} minutos...")
            time.sleep(wait_seconds)
            print(f"  ✅ Continuando...")

def safe_request(func, client, *args, **kwargs):
    max_retries = 10
    for attempt in range(max_retries):
        try:
            return func(*args, **kwargs)
        except GithubException as e:
            if e.status in [403, 429]:
                print(f"  ⚠️  GitHub bloqueó la petición (intento {attempt + 1}/{max_retries})")
                wait_for_rate_limit(client)
            else:
                raise e
        except Exception as e:
            print(f"  ⚠️  Error inesperado: {e}, reintentando en 30 segundos...")
            time.sleep(30)
    raise Exception("Se agotaron los reintentos")

def get_issues(repo, repo_id, since=None, client=None, upsert_fn=None, save_progress_fn=None, batch_size=200):
    total_saved = 0
    batch = []

    try:
        if since:
            since_date = datetime.fromisoformat(since)
            issues = repo.get_issues(state='all', since=since_date)
        else:
            issues = repo.get_issues(state='all')

        print(f"  → Descargando issues...")

        for i, issue in enumerate(issues, 1):
            try:
                if issue.pull_request:
                    continue

                batch.append({
                    'github_id': issue.id,
                    'number': issue.number,
                    'title': issue.title,
                    'state': issue.state,
                    'created_at': issue.created_at.isoformat(),
                    'updated_at': issue.updated_at.isoformat(),
                    'closed_at': issue.closed_at.isoformat() if issue.closed_at else None,
                    'author': issue.user.login if issue.user else None
                })

                # Guardar lote cada batch_size
                if len(batch) >= batch_size:
                    upsert_fn(repo_id, batch)
                    total_saved += len(batch)
                    # Guardar la fecha del último issue del lote
                    if save_progress_fn:
                        save_progress_fn(repo_id, batch[-1]['updated_at'])
                    print(f"  → Issues guardados hasta ahora: {total_saved}")
                    batch = []
                    wait_for_rate_limit(client)

            except GithubException as e:
                if e.status in [403, 429]:
                    print(f"  ⚠️  Bloqueado en issue {i}, esperando...")
                    wait_for_rate_limit(client)
                else:
                    print(f"  ⚠️  Error en issue {i}: {e}, saltando...")
                    continue

        # Guardar el último lote que quedó
        if batch:
            upsert_fn(repo_id, batch)
            total_saved += len(batch)

    except Exception as e:
        print(f"Error obteniendo issues: {e}")

    print(f"  → {total_saved} issues guardados en total ✅")
    return total_saved

def get_commits(repo, repo_id, since=None, client=None, upsert_fn=None, save_progress_fn=None, batch_size=200):
    total_saved = 0
    batch = []

    try:
        if since:
            since_date = datetime.fromisoformat(since)
            commits = repo.get_commits(since=since_date)
        else:
            commits = repo.get_commits()

        print(f"  → Descargando commits...")

        for i, commit in enumerate(commits, 1):
            try:
                batch.append({
                    'sha': commit.sha,
                    'message': commit.commit.message[:500],
                    'author': commit.commit.author.name if commit.commit.author else None,
                    'author_email': commit.commit.author.email if commit.commit.author else None,
                    'committed_at': commit.commit.author.date.isoformat() if commit.commit.author else None
                })

                # Guardar lote cada batch_size
                if len(batch) >= batch_size:
                    upsert_fn(repo_id, batch)
                    total_saved += len(batch)
                    # Guardar la fecha del último commit del lote
                    if save_progress_fn:
                        save_progress_fn(repo_id, batch[0]['committed_at'])
                    print(f"  → Commits guardados hasta ahora: {total_saved}")
                    batch = []
                    wait_for_rate_limit(client)

            except GithubException as e:
                if e.status in [403, 429]:
                    print(f"  ⚠️  Bloqueado en commit {i}, esperando...")
                    wait_for_rate_limit(client)
                else:
                    print(f"  ⚠️  Error en commit {i}: {e}, saltando...")
                    continue

        # Guardar el último lote que quedó
        if batch:
            upsert_fn(repo_id, batch)
            total_saved += len(batch)

    except Exception as e:
        print(f"Error obteniendo commits: {e}")

    print(f"  → {total_saved} commits guardados en total ✅")
    return total_saved

def extract_repository(repo_full_name, repo_id, since=None, upsert_issues_fn=None, upsert_commits_fn=None, save_progress_fn=None):
    client = get_github_client()

    print(f"\nExtrayendo datos de {repo_full_name}...")
    wait_for_rate_limit(client)

    repo = safe_request(client.get_repo, client, repo_full_name)

    repo_data = {
        'full_name': repo.full_name,
        'name': repo.name,
        'owner': repo.owner.login,
        'description': repo.description,
        'private': repo.private,
        'url': repo.html_url
    }

    total_issues = get_issues(repo, repo_id, since, client, upsert_issues_fn, save_progress_fn)
    total_commits = get_commits(repo, repo_id, since, client, upsert_commits_fn, save_progress_fn)

    return repo_data, total_issues, total_commits