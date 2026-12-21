# Cópias de segurança

## Automáticas (serviço `backup`)
O `docker compose up -d` arranca o serviço `backup`, que todos os dias à hora `BACKUP_HOUR` (2 h por omissão):
1. faz `pg_dump` da base de dados para `backups/dxcrm-AAAAMMDD-HHMMSS.dump`;
2. arquiva os documentos carregados em `backups/uploads-AAAAMMDD-HHMMSS.tar.gz`;
3. apaga as cópias com mais de `BACKUP_RETENTION_DAYS` dias (14 por omissão);
4. escreve o estado em `backups/last_backup.json`.

A página **Administração › Monitorização do sistema** (Super Administrador) mostra a última cópia e avisa se tiver
mais de 30 horas ou se a última tentativa falhou.

Cópia imediata:
```bash
docker compose exec backup /bin/sh /usr/local/bin/backup-loop.sh now
```
Também existem `scripts/backup.ps1` (Windows) e `scripts/backup.sh` (Linux) para cópias manuais.

> A pasta `backups/` fica no mesmo computador. Copie-a regularmente para outro local (disco externo, NAS ou
> armazenamento na nuvem da DX). Uma cópia que só existe no mesmo disco não protege contra avarias do disco.

## Repor uma cópia
**Atenção: substitui todos os dados atuais.** Pede confirmação escrevendo `REPOR`.

Windows:
```powershell
.\scripts\restore.ps1 backups\dxcrm-20261221-020000.dump backups\uploads-20261221-020000.tar.gz
```
Linux:
```bash
./scripts/restore.sh backups/dxcrm-20261221-020000.dump backups/uploads-20261221-020000.tar.gz
```
O ficheiro de documentos é opcional. O backend e o worker são parados durante a reposição e voltam a arrancar no fim.

Recomenda-se testar a reposição de vez em quando num computador de testes.
