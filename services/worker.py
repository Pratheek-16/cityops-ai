"""Production worker entry point."""

from services.ingestion.worker import build_worker


def main() -> None:
    worker = build_worker()
    try:
        worker.run_forever()
    finally:
        worker.consumer.close()


if __name__ == "__main__":
    main()
