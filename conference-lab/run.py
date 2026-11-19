"""Start services with the repository's private .env, using uv's dotenv reader."""
import argparse
import os
from pathlib import Path
import sys

LAB = Path(__file__).resolve().parent
ROOT = LAB.parent
PATH_KEYS = ("CONFLAB_DB", "CONFLAB_DATA", "CONFLAB_IMAGE_ROOT")


def normalized_env(env):
    result = dict(env)
    for key in PATH_KEYS:
        if result.get(key):
            path = Path(result[key]).expanduser()
            result[key] = str(path if path.is_absolute() else ROOT / path)
    return result


def main():
    loaded = sys.argv[1:2] == ["--loaded"]
    argv = sys.argv[2:] if loaded else sys.argv[1:]
    parser = argparse.ArgumentParser(description="루트 .env를 읽어 API 또는 AI 작업자를 실행합니다.")
    parser.add_argument("service", choices=("api", "worker", "prototype", "seed"))
    parser.add_argument("args", nargs=argparse.REMAINDER)
    args = parser.parse_args(argv)
    project = LAB / ("backend" if args.service in ("api", "seed") else "prototype")
    if not loaded:
        env_file = ROOT / ".env"
        if not env_file.is_file():
            parser.error("루트 .env가 없습니다. .env.example을 .env로 복사하고 값을 입력하세요.")
        env = {**os.environ, "UV_PROJECT_ENVIRONMENT": ".venv.nosync"}
        os.chdir(ROOT)
        os.execvpe("uv", ["uv", "run", "--project", str(project), "--env-file", str(env_file),
                          "python", str(Path(__file__).resolve()), "--loaded", args.service, *args.args], env)
    env = normalized_env(os.environ)
    os.chdir(project)
    if args.service == "api":
        command = ["-m", "uvicorn", "conflab_api.app:app", "--port", "8000", *args.args]
    elif args.service == "seed":
        db = env.get("CONFLAB_DB") or str(LAB / "backend/data.nosync/conflab.db")
        command = ["-m", "conflab_db.seed", db, *args.args]
    else:
        command = ["-m", "conflab", *(["worker"] if args.service == "worker" else []), *args.args]
    os.execve(sys.executable, [sys.executable, *command], env)


if __name__ == "__main__":
    main()
