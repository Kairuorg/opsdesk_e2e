# Öğrenci preflight kontrol listesi (tek sayfa)

Eğitimden **en az bir gün önce** tamamlayın. Her adımın ayrıntısı ve Windows komutları: [preflight.md](preflight.md). Takıldığınız adımı eğitmene eğitimden önce bildirin.

| # | Kontrol | Komut | Beklenen | ✔ |
|---|---|---|---|---|
| 1 | Python 3.12+ | `python3 --version` (Windows: `py -3.12 --version`) | `Python 3.12.x` veya üstü | ☐ |
| 2 | Git ve kimlik | `git --version` · `git config user.name` · `git config user.email` | Sürüm, adınız, e-postanız | ☐ |
| 3 | Claude Code | `claude --version` | `2.1.x`; `claude` sohbet ekranı açılıyor | ☐ |
| 4 | Fork + klon + dal | Preflight adım 2 | `git branch --show-current` → `ops-201/day3`; `git remote -v` → `origin` (fork) ve `upstream` | ☐ |
| 5 | Sanal ortam + kurulum | Preflight adım 3 | `python -m pip check` → `No broken requirements found.` | ☐ |
| 6 | Başlangıç testleri | `python scripts/verify_start_state.py` | Son satır `RESULT: OK` (32 bilinçli hata, 0 regresyon) | ☐ |
| 7 | Veritabanı | `python -m app.seed` | Hata yok; `var/opsdesk.db` oluştu | ☐ |
| 8 | API | `python -m uvicorn app.main:app --port 8000`, sonra tarayıcıda <http://127.0.0.1:8000/health> | `{"status":"ok","incidents":13}` | ☐ |
| 9 | MCP onayı | `claude` → `.mcp.json`'u okuyun → `opsdesk`'i onaylayın → `/mcp` | `opsdesk` bağlı, 2 araç | ☐ |
| 10 | MCP durumu | `claude mcp list` | `opsdesk: python -m mcp_server.server - ✓ Connected` | ☐ |
| 11 | Sandbox | macOS: ek iş yok · Linux/WSL2: `command -v bwrap socat` · Windows: preflight adım 6 | macOS: `claude` açılıyor · Linux/WSL2: iki yol yazdırılıyor · Windows: sandbox **açıkça** kapatıldı ve bunu biliyorsunuz | ☐ |
| 12 | GitHub push | `git push -u origin ops-201/day3` | Hata yok; dal fork'unuzda görünüyor | ☐ |

## Bilmeniz gerekenler

- **Desteklenen platform:** Yalnızca macOS Apple Silicon doğrulandı. Windows, WSL2 ve Linux **doğrulanmadı**; Intel Mac büyük olasılıkla kurulmaz. Bu ortamlardan birindeyseniz eğitmene önceden haber verin.
- **Kişisel API anahtarı ya da GitHub belirteci** hiçbir dosyaya yazılmaz, sohbete yapıştırılmaz.
- **Maliyet:** Zorunlu görevlerin hiçbiri ücretli API çağrısı gerektirmez. Claude Code kullanımı kurumunuzun erişimine göre ücretlendirilir.
- **Eğitim günü** paket indirmeniz gerekmez. İnternet yalnızca Claude Code ve GitHub için gerekir.
