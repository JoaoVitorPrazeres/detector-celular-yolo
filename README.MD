# Detector de celulares com YOLO

Aplicação local de visão computacional que detecta celulares com YOLO e oferece
um painel web para acompanhar a câmera ao vivo e consultar as capturas.

## Recursos

- Transmissão ao vivo com marcações das detecções.
- Controles para iniciar e parar a detecção.
- Indicadores de desempenho e horário da última captura.
- Galeria paginada de imagens salvas localmente.
- Filtro automático da galeria por período de datas.
- Acesso à interface e à API protegido por autenticação HTTP Basic.
- Fonte de vídeo configurável: webcam, arquivo de vídeo ou câmera RTSP.

## Estrutura do projeto

```text
.
├── app/
│   ├── api/              # Aplicação FastAPI, autenticação e rotas
│   ├── core/             # Configuração e logging
│   ├── domain/           # Entidades e interfaces
│   ├── infrastructure/   # YOLO, vídeo, anotação e armazenamento
│   ├── services/         # Serviço de detecção e publicação de frames
│   └── static/           # Interface web (HTML, CSS e JavaScript)
├── models/               # Pesos locais do modelo YOLO
├── src/detector_celular/ # CLI legado com janela OpenCV e envio Samba
├── tests/
├── main.py               # Ponto de entrada do CLI legado
└── requirements.txt
```

## Requisitos

- Python e `pip`.
- Uma webcam, um arquivo de vídeo ou uma câmera RTSP acessível.
- Pesos YOLO compatíveis. O caminho padrão é `models/yolo11n.pt`.

## Instalação completa

Os passos abaixo preparam a aplicação web em Linux/macOS, partindo de um clone
novo. No Windows, use o comando de ativação indicado na etapa 2.

1. Clone o repositório e entre na pasta:

```bash
git clone https://github.com/JoaoVitorPrazeres/detector-celular-yolo.git
cd detector-celular-yolo
```

2. Crie e ative um ambiente virtual:

```bash
python -m venv .venv
source .venv/bin/activate
```

No Windows:

```powershell
.venv\Scripts\activate
```

3. Instale as dependências:

```bash
pip install -r requirements.txt
```

4. Crie o diretório do modelo e o diretório para as capturas, depois copie o
   arquivo de configuração de exemplo:

```bash
mkdir -p models capturas
cp .env.example .env
```

Edite o `.env` criado e altere os valores correspondentes abaixo, mantendo as
demais configurações do exemplo. Para uma instalação local, use um diretório de
capturas dentro do projeto e defina suas próprias credenciais:

```dotenv
CAMERA_SOURCE=0
MODEL_PATH=models/yolo11n.pt
IMAGE_DIRECTORY=./capturas
AUTH_USERNAME=operador
AUTH_PASSWORD=troque-por-uma-senha-forte
```

`CAMERA_SOURCE=0` seleciona a primeira webcam. Para usar um arquivo de vídeo,
informe seu caminho; para uma câmera de rede, use a URL RTSP. O diretório
configurado em `IMAGE_DIRECTORY` precisa ser gravável pelo usuário que executa
a aplicação. Não compartilhe o `.env` nem use senhas fracas.

5. Baixe os pesos YOLOv11n para o caminho configurado. O comando usa o
   download automático do Ultralytics e requer acesso à internet na primeira
   execução:

```bash
python -c 'from ultralytics import YOLO; YOLO("yolo11n.pt").save("models/yolo11n.pt")'
```

Depois que o modelo estiver salvo localmente, a aplicação pode carregá-lo sem
baixá-lo novamente.

## Executar a aplicação web

Inicie o servidor:

```bash
uvicorn app.main:app --host 127.0.0.1 --port 8000
```

Abra <http://127.0.0.1:8000> no navegador e autentique-se com as credenciais
configuradas no `.env`. A detecção começa somente quando você clicar em
**Iniciar detecção**. O botão **Parar** encerra a captura.

Por padrão, o servidor escuta apenas na própria máquina. Para acessá-lo de
outro dispositivo na rede local, inicie com
`uvicorn app.main:app --host 0.0.0.0 --port 8000` e acesse pelo endereço IP do
computador que executa a aplicação. Faça isso apenas em uma rede confiável,
com credenciais fortes; não exponha o servidor diretamente à internet.

## Configuração da aplicação web

As configurações são lidas de variáveis de ambiente ou do arquivo `.env`.
Variáveis definidas no ambiente têm precedência.

| Variável | Padrão | Descrição |
|---|---|---|
| `CAMERA_SOURCE` | `0` | Índice da webcam, caminho de vídeo ou URL RTSP |
| `MODEL_PATH` | `models/yolo11n.pt` | Caminho dos pesos YOLO |
| `IMAGE_DIRECTORY` | `/srv/compartilhada` | Diretório local onde as capturas são salvas |
| `CONFIDENCE` | `0.25` | Confiança mínima das detecções (de 0 a 1) |
| `PROCESS_EVERY_N_FRAMES` | `4` | Processa um quadro a cada N quadros recebidos |
| `JPEG_QUALITY` | `80` | Qualidade JPEG da transmissão e das capturas |
| `CAPTURE_COOLDOWN_SECONDS` | `1` | Intervalo mínimo entre capturas |
| `AUTH_USERNAME` | obrigatório | Usuário da interface e da API |
| `AUTH_PASSWORD` | obrigatório | Senha da interface e da API |
| `LOG_LEVEL` | `INFO` | Nível de logging |

Para usar uma câmera RTSP, por exemplo, defina `CAMERA_SOURCE` como
`rtsp://usuario:senha@host:554/caminho`. URLs podem conter credenciais:
proteja seu `.env` e evite compartilhar a URL em logs ou capturas de tela.

O diretório de imagens precisa existir ou ser criável pelo usuário que executa
a aplicação. Para salvar em um compartilhamento Samba, monte-o no sistema
operacional e configure `IMAGE_DIRECTORY` com o caminho desse ponto de montagem.
A aplicação web grava no diretório local configurado, organizando as capturas
por data em `AAAA/MM/DD`. As imagens antigas que já estejam diretamente na raiz
do diretório continuam aparecendo na galeria. As variáveis `SAMBA_*` abaixo
pertencem ao CLI legado.

## Compartilhamento Samba para o CLI legado

O comando `python main.py` executa o detector antigo em uma janela OpenCV e
envia as capturas para um compartilhamento Samba. A aplicação web não usa
diretamente as credenciais Samba: ela salva em `IMAGE_DIRECTORY`.

Os passos a seguir criam o compartilhamento `SharedFolder` no Ubuntu. Use um
usuário Linux existente; ele será também o usuário de autenticação do Samba.

Instale o Samba e as ferramentas de teste:

```bash
sudo apt update
sudo apt install samba smbclient
```

Crie a pasta e conceda acesso ao seu usuário:

```bash
sudo mkdir -p /srv/samba/SharedFolder
sudo chown "$USER":"$USER" /srv/samba/SharedFolder
sudo chmod 2770 /srv/samba/SharedFolder
```

Adicione ao final de `/etc/samba/smb.conf` esta configuração. Troque
`seu_usuario` pelo nome retornado por `id -un`:

```ini
[SharedFolder]
   path = /srv/samba/SharedFolder
   browseable = yes
   read only = no
   guest ok = no
   valid users = seu_usuario
   create mask = 0660
   directory mask = 2770
```

Cadastre uma senha Samba e valide/reinicie o serviço:

```bash
sudo smbpasswd -a "$USER"
sudo testparm
sudo systemctl restart smbd
```

Teste o compartilhamento localmente:

```bash
smbclient //127.0.0.1/SharedFolder -U "$USER" -c 'ls'
```

No `.env` usado pelo CLI, configure `SAMBA_USERNAME`, `SAMBA_PASSWORD` e
`SAMBA_SHARE_NAME=SharedFolder`. `SAMBA_SERVER` deve ser o IP da máquina que
hospeda o compartilhamento; use `127.0.0.1` apenas quando o detector e o
servidor Samba estiverem na mesma máquina. Não exponha o compartilhamento
diretamente à internet.

## Executar o CLI legado

Com o ambiente virtual ativado e as variáveis `SAMBA_*` configuradas no `.env`:

```bash
python main.py
```

Pressione `q` na janela do vídeo para encerrar.
