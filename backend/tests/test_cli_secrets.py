import tempfile
import unittest
from pathlib import Path

from dotenv import dotenv_values

from app.cli import initialize_secret_files


class SecretInitializationTests(unittest.TestCase):
    def test_initialization_replaces_placeholders_and_is_idempotent(self):
        with tempfile.TemporaryDirectory() as directory:
            repository_root = Path(directory)
            docker_directory = repository_root / "deploy" / "docker"
            docker_directory.mkdir(parents=True)
            (repository_root / ".env").write_text("DATABASE_URL=test\n", encoding="utf-8")
            (docker_directory / ".env.docker.example").write_text(
                "POSTGRES_DB=it_tickets\n"
                "POSTGRES_PASSWORD=change-this-local-password\n"
                "JWT_SECRET=change-this-to-a-long-random-jwt-secret\n",
                encoding="utf-8",
            )

            initialize_secret_files(repository_root)
            local_values = dotenv_values(repository_root / ".env")
            docker_values = dotenv_values(docker_directory / ".env.docker")
            first_jwt_secret = docker_values["JWT_SECRET"]

            self.assertGreaterEqual(len(local_values["JWT_SECRET"]), 32)
            self.assertTrue(local_values["DATABASE_URL"].startswith("postgresql+psycopg://"))
            self.assertGreaterEqual(len(docker_values["POSTGRES_PASSWORD"]), 16)
            self.assertGreaterEqual(len(first_jwt_secret), 32)

            changed = initialize_secret_files(repository_root)
            second_values = dotenv_values(docker_directory / ".env.docker")
            self.assertEqual(changed, [])
            self.assertEqual(second_values["JWT_SECRET"], first_jwt_secret)


if __name__ == "__main__":
    unittest.main()
