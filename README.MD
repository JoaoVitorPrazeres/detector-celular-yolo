# Detector de Celulares com YOLO

Projeto em Python para detectar celulares pela webcam com YOLO e enviar imagens detectadas para um compartilhamento Samba.

## Estrutura

```text
.
├── main.py                     # Ponto de entrada
├── models/                     # Pesos do modelo YOLO
├── src/detector_celular/
│   ├── config.py               # Configuração por variáveis de ambiente
│   ├── detector.py             # Captura e detecção
│   ├── samba.py                # Envio para Samba
│   └── main.py                 # Inicialização da aplicação
├── requirements.txt
└── .env.example
```

## Tecnologias

- Python
- Ultralytics YOLO
- OpenCV
- SMBProtocol

## Instalação

Crie um ambiente virtual e instale as dependências:

```bash
python -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

Copie `.env.example` para `.env` e preencha as credenciais do Samba.
`SAMBA_SHARE_NAME` precisa ser o nome exato de um compartilhamento publicado
pelo servidor, não apenas o nome de uma pasta existente no disco.

Para consultar os compartilhamentos disponíveis em Linux:

```bash
smbclient -L //192.168.1.196 -U seu_usuario
```

Use o nome listado em `Disk` como `SAMBA_SHARE_NAME` no `.env`.

## Execução

Exportando as variáveis manualmente:

```bash
export SAMBA_USERNAME="usuario"
export SAMBA_PASSWORD="senha"
python main.py
```

O vídeo termina ao pressionar `q`.

## Configuração

| Variável | Padrão | Descrição |
|---|---|---|
| `SAMBA_USERNAME` | obrigatório | Usuário do Samba |
| `SAMBA_PASSWORD` | obrigatório | Senha do Samba |
| `SAMBA_SERVER` | `192.168.1.101` | Endereço do servidor |
| `SAMBA_SHARE_NAME` | `SharedFolder` | Nome do compartilhamento |
| `CAMERA_INDEX` | `0` | Índice da webcam |
| `FRAME_WIDTH` | `640` | Largura dos quadros |
| `FRAME_HEIGHT` | `480` | Altura dos quadros |
| `CAMERA_FPS` | `30` | FPS solicitado à câmera |
| `INFERENCE_SIZE` | `640` | Resolução de entrada do YOLO |
| `CONFIDENCE` | `0.25` | Confiança mínima da detecção |
| `CAPTURE_INTERVAL_SECONDS` | `1` | Intervalo mínimo entre imagens |
| `MODEL_PATH` | `models/yolo11n.pt` | Caminho do modelo |
