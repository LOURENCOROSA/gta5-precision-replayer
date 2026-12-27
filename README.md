# GTA V Precision Replayer

Ferramenta externa de alta precisão para **captura sincronizada de tela** e **replicação determinística de ações** (teclado e mouse) no GTA V (`GTA5.exe` Legacy e `GTA5_Enhanced.exe`), sem depender de offsets de memória do jogo.

## Arquitetura

- **Captura de input (`raw_input.py`)**: janela Win32 `HWND_MESSAGE` registrando `WM_INPUT` (`RIDEV_INPUTSINK`). Captura `MakeCode` + flags `E0`/`E1` (teclado), deltas relativos brutos `lLastX`/`lLastY`, botões (`left`, `right`, `middle`, `x1`, `x2`) e scroll vertical/horizontal com timestamps QPC em microssegundos. Ignora eventos próprios via `dwExtraInfo = 0x45504853` e ignora hotkeys de controle (`F7`–`F10`).
- **Reprodução de input (`timing.py` + `win32_api.py` + `engine.py`)**: `timeBeginPeriod(1)` + espera híbrida (sleep curto + spin-wait QPC) despachando `SendInput` com `KEYEVENTF_SCANCODE` e `MOUSEEVENTF_MOVE` relativo. Qualquer erro, perda de foco, fechamento da janela ou abort (`F10`) libera todas as teclas e botões mantidos pressionados.
- **Captura de tela (`capture.py`)**: DXGI Desktop Duplication via `dxcam` (primário, monitor-aware) com fallback automático para `mss`. Gravação assíncrona em fila limitada com `Pillow` para não bloquear o loop de input.
- **Sincronização visual (`vision_sync.py`)**: fingerprints em luminância (`float32`), métrica combinada MAE + ZNCC (estável em telas sólidas/loading), *start-gate* contra o frame `#0`, checkpoints visuais (`F9`) com rebase do relógio QPC e relatório de drift pós-replay.

## Hotkeys globais

| Tecla | Ação |
| --- | --- |
| `F7` | Iniciar / parar gravação |
| `F8` | Iniciar / parar reprodução |
| `F9` | Marcar checkpoint visual (durante gravação) |
| `F10` | Parada de emergência (libera teclas e botões imediatamente) |

## Requisitos de ambiente

- Windows 10/11 x64
- Python 3.14 (ou >= 3.11) e `uv`
- Dependências fixadas em `requirements.txt`: `numpy==2.5.5`, `pillow==13.0.0`, `mss==10.2.0`, `dxcam==0.3.0`

## Trava de Posição Inicial + Ghost Overlay

Para evitar deriva quando o personagem ou a câmera não começam exatamente no ponto inicial da gravação:

- **Trava + Ghost Inicial** (ativada por padrão em `config.json`): ao pressionar `F8` / **Reproduzir**, o app exibe um **Ghost translúcido click-through** (os cliques passam direto para o jogo/Opera) e **oculto da captura de tela** (`WDA_EXCLUDEFROMCAPTURE`).
- **Checagem dupla (Cena + Minimapa)**: além da cena inteira, compara o interior do minimapa do GTA V (`0.015, 0.805, 0.156, 0.960`) para exigir posição e orientação corretas.
- **Dicas direcionais**: usa correlação de fase 2D (FFT) para mostrar `← VIRE ESQUERDA`, `VIRE DIREITA →`, `↑ OLHE CIMA`, `↓ OLHE BAIXO`.
- **Trava de estabilidade (`0.4s`)**: só libera o replay depois de manter cena e minimapa alinhados continuamente.
- **Prévia Ghost**: botão na interface para abrir/fechar o Ghost da sessão selecionada antes mesmo de apertar `F8`.
- **Limpar gravações**: botões **Excluir** e **Limpar Tudo** na interface, ou pela CLI (`delete-session --session ...` e `clear-sessions --yes`).

## Modo Opera / Cloud Gaming

O perfil padrão salvo em `config.json` é `opera_cloud`:

- **Detecção automática**: o botão **Auto Opera / GTA** (e `--pick-opera` na CLI) prioriza abas do Opera/navegador com títulos de GTA V, Xbox Cloud, GeForce NOW ou Boosteroid, e cai para qualquer janela `opera.exe` / `opera_gx.exe`.
- **Crop de barra/lateral**: quando o Opera não está em tela cheia (`F11`), `roi_mode: "opera_windowed"` recorta `[0.04, 0.10, 1.0, 1.0]` para ignorar abas, barra de endereço e barra lateral nas comparações visuais. Em tela cheia (`F11`), desmarque **Crop barra/lateral Opera** ou troque para `fullscreen`.
- **Pointer Lock**: `click_canvas_for_pointer_lock: true` clica no centro da área útil (ou ROI) antes de iniciar o replay para que o navegador capture deltas relativos do mouse.
- **Tolerância a compressão de stream**: `zncc_weight: 0.65`, `start_threshold: 0.82` e `checkpoint_threshold: 0.80` lidam melhor com artefatos e variação de brilho H.264/AV1.
- **EPP temporário**: a opção **Desativar EPP só durante execução** (`temp_disable_epp`) usa `SPI_SETMOUSE` apenas em memória (`fWinIni = 0`) e restaura os valores originais ao encerrar.
- **Nota sobre Xbox Cloud Gaming**: se a página do stream aceitar apenas controle (gamepad), teclado/mouse não controla o jogo até ativar suporte a teclado/mouse (nativo do serviço ou emulador de controle).

Para alternar entre perfis pela CLI:

```powershell
.venv\Scripts\python.exe main.py config --show
.venv\Scripts\python.exe main.py config --profile opera_cloud
.venv\Scripts\python.exe main.py config --profile native_gta5
```

## Configuração recomendada no GTA V

1. **Mouse Input Method**: `Raw Input` (para que deltas relativos do `SendInput` tenham resposta 1:1).
2. **Windows**: desative *Aprimorar precisão do ponteiro* (`Enhance Pointer Precision`) e mantenha a mesma velocidade do ponteiro entre gravação e replay. O programa lê `SPI_GETMOUSESPEED` e `SPI_GETMOUSE` e avisa em caso de divergência.
3. **Janela**: *Sem bordas (Windowless/Borderless)* facilita captura DXGI/MSS e monitoramento visual; mantenha a mesma resolução cliente entre gravação e replay.
4. **Permissões (UIPI)**: se o GTA V estiver rodando como Administrador, execute este programa também como Administrador — caso contrário o Windows bloqueia `SendInput` silenciosamente.

## Como rodar

### Interface gráfica

Dê duplo clique em `iniciar.bat`, ou rode:

```powershell
uv venv .venv --python 3.14
uv pip install --python .venv\Scripts\python.exe -r requirements.txt
.venv\Scripts\python.exe main.py gui
```

### Linha de comando (CLI)

```powershell
.venv\Scripts\python.exe main.py self-check
.venv\Scripts\python.exe main.py list-windows
.venv\Scripts\python.exe main.py list-sessions
.venv\Scripts\python.exe main.py record --name "rota_teste" --fps 30 --duration 15
.venv\Scripts\python.exe main.py replay --session "sessions\20261225_000000_rota_teste" --dry-run
.venv\Scripts\python.exe main.py replay --session "sessions\20261225_000000_rota_teste" --start-gate --checkpoints --speed 1.0
```

## Formato de sessão

Cada gravação cria `sessions/<YYYYMMDD_HHMMSS>_<slug>/`:

- `session.json` — metadados (`schema_version`, executável/classe/título, rect cliente, backend, FPS, formato de imagem, configurações de mouse, estatísticas)
- `events.jsonl` — eventos brutos de teclado/mouse com `t_us` monotônico
- `frames.jsonl` — índice de frames salvos, flags de checkpoint e snapshot de teclas/botões pressionados
- `frames/frame_XXXXXX.jpg|png` — imagens da gameplay
- `replay_reports/replay_<YYYYMMDD_HHMMSS>.json` — relatório de jitter de agendamento (em microssegundos) e drift visual pós-replay

## Executável (`.exe`) e Instalação no Windows

Para gerar o executável único (`dist\EPHS-GTA5-Replayer.exe`) e o pacote instalável por usuário (`dist\Instalar.bat` + `dist\Desinstalar.bat`):

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File build_exe.ps1
```

- **Modo portátil**: copie `dist\EPHS-GTA5-Replayer.exe` para qualquer pasta com permissão de escrita e execute diretamente (`config.json` e `sessions\` ficam ao lado do `.exe`).
- **Modo instalado (por usuário, sem exigir Admin)**: execute `dist\Instalar.bat`. Ele instala em `%LOCALAPPDATA%\Programs\EPHS-GTA5-Replayer`, cria atalhos no Menu Iniciar e na Área de Trabalho e registra o desinstalador em Configurações → Aplicativos (`HKCU`).
- **Instalador gráfico Inno Setup (opcional)**: se você instalar o Inno Setup 6, compile `packaging\installer.iss` com `iscc` para gerar `dist\EPHS-GTA5-Replayer-Setup.exe`.

## Limitações honestas

- Não lê memória do jogo nem aplica offsets de `GTA5.exe`; a precisão depende de estado inicial alinhado, mesma resolução/sensibilidade e física determinística da cena.
- Em corridas ou tráfego aleatório do GTA V, NPCs e pequenos desvios de frame-time podem divergir mesmo com replay sub-milissegundo; use *Start-Gate* e *Checkpoints Visuais* (`F9`) para reduzir deriva.
