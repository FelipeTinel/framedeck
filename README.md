# Frame Deck

MVP de versionamento visual e revisão colaborativa para equipas de HQ e multimédia, desenhado para operar a custo zero ($0) com transferências diretas e processamento de previews no browser.

## Stack

- **Frontend:** React + TypeScript + Vite + Tailwind CSS + TanStack Query + Web Worker (`hash-wasm` + `ag-psd`)
- **Backend:** FastAPI + Pydantic + SQLModel + Alembic
- **Base de Dados:** PostgreSQL (Neon Free em produção / Docker local)
- **Armazenamento:** Cloudflare R2 via Presigned URLs (MinIO local via Docker)
- **Edge / Proxy:** Cloudflare Pages + Pages Functions (`/api/*` *first-party*)

## Documentação e Planeamento

- [Plano de Implementação do MVP](docs/implementation-plan.md) — ADRs, `RF-01`..`RF-24`, Non-Goals, schema de 12 tabelas, autenticação, contratos Pydantic, DX local, testes críticos, mapa de telas, matriz de rastreabilidade e roadmap de 4 sprints.
- [Skill do Projeto (`framedeck-mvp-plan`)](.agents/skills/framedeck-mvp-plan/SKILL.md) — invariantes arquiteturais e guia rápido carregado automaticamente por agentes neste repositório.
