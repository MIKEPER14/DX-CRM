"""Worker assíncrono do DX-CRM (serviço `worker` do Docker): `python -m app.worker`.

Corre as tarefas periódicas (sincronizações, conversões, email, relatórios agendados, verificações de automação) e
a fila persistente de automações, fora do processo da API.
"""
import logging
import signal
import sys
import time

from .config import get_settings
from .services import scheduler


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    log = logging.getLogger("dx.worker")
    if get_settings().environment == "test":
        log.error("O worker não corre em ambiente de testes.")
        sys.exit(1)
    signal.signal(signal.SIGTERM, lambda *_: sys.exit(0))
    scheduler.start(force=True)
    log.info("Worker DX-CRM iniciado.")
    while True:
        time.sleep(3600)


if __name__ == "__main__":
    main()
