# Detector de celulares com YOLO

Aplicação local de visão computacional que detecta celulares com YOLO e oferece
um painel web para acompanhar várias câmeras ao vivo e consultar as capturas.

## Recursos

- Monitoramento simultâneo de câmeras, cada uma com serviço e modelo YOLO próprios.
- Captura e inferência desacopladas em fontes ao vivo, priorizando o frame mais recente.
- Reconexão progressiva de webcam e streams RTSP/HTTP/HTTPS; arquivos de vídeo encerram no fim.
- Controles, status, FPS e horário da última detecção por câmera.
- Cadastro de câmeras RTSP, HTTP/HTTPS e USB pela interface, com configuração persistente.
- Edição e remoção de câmeras cadastradas pela interface, quando estão paradas.
- Galeria paginada de imagens salvas localmente.
- Filtro automático da galeria por período de datas.
- Acesso à interface e à API protegido por autenticação HTTP Basic.
- Criação de usuário e senha no primeiro acesso, quando não definidos no `.env`.
- Fonte de vídeo configurável: webcam, arquivo de vídeo ou câmera RTSP/HTTP/HTTPS.

## Estrutura do projeto

```text
.
├── app/
│   ├── api/              # Aplicação FastAPI, autenticação e rotas
│   ├── core/             # Configuração e logging
│   ├── domain/           # Entidades e interfaces
│   ├── infrastructure/   # YOLO, vídeo, anotação e armazenamento
│   ├── services/         # Gerenciamento de câmeras, detecção e publicação de frames
│   └── static/           # Interface web (HTML, CSS e JavaScript)
├── models/               # Pesos locais do modelo YOLO
├── src/detector_celular/ # CLI legado com janela OpenCV e envio Samba
├── tests/
├── main.py               # Ponto de entrada do CLI legado
└── requirements.txt
```

## Requisitos

- Python e `pip`.
- Uma webcam, um arquivo de vídeo ou um stream de câmera RTSP/HTTP/HTTPS acessível.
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
capturas dentro do projeto. Você pode definir as credenciais no `.env` ou
deixá-las vazias e criá-las ao abrir a aplicação pela primeira vez:

```dotenv
CAMERAS=
CAMERA_SOURCE=0
MODEL_PATH=models/yolo11n.pt
IMAGE_DIRECTORY=./capturas
AUTH_USERNAME=
AUTH_PASSWORD=
```

`CAMERA_SOURCE=0` seleciona a primeira webcam no modo de compatibilidade de uma
câmera. Para várias câmeras, deixe `CAMERAS` vazio no `.env` e configure a lista
JSON descrita abaixo. O diretório configurado em `IMAGE_DIRECTORY` precisa ser
gravável pelo usuário que executa a aplicação. Não compartilhe o `.env` nem use
senhas fracas.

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
uvicorn app.main:app --host 127.0.0.1 --port 8765
```

Abra <http://127.0.0.1:8765/static/index.html> no navegador e autentique-se
com as credenciais
configuradas no `.env`. Se `AUTH_USERNAME` e `AUTH_PASSWORD` estiverem vazios,
a primeira visita mostrará um formulário para criar o usuário e a senha (mínimo
de 12 caracteres). Após criar a conta, você entra automaticamente. Nos próximos
acessos, use a tela de login; a sessão fica em um cookie protegido e expira após
12 horas. As credenciais criadas ficam em `.auth-config.json`, com a senha
armazenada como hash; esse arquivo não deve ser compartilhado. A detecção começa
somente quando você clicar em **Iniciar** no cartão da câmera desejada. Cada
câmera pode ser iniciada e parada independentemente.

Para evitar o limite de conexões simultâneas dos navegadores para streams
MJPEG, a interface mantém aberto apenas o vídeo da câmera selecionada. Os
status e FPS de todas as câmeras continuam sendo atualizados.

Por padrão, o servidor escuta apenas na própria máquina. Para acessá-lo de
outro dispositivo na rede local, inicie com
`uvicorn app.main:app --host 0.0.0.0 --port 8765` e acesse
`http://<IP-DO-COMPUTADOR>:8765/static/index.html` pelo endereço IP do
computador que executa a aplicação. Faça isso apenas em uma rede confiável,
com credenciais fortes; não exponha o servidor diretamente à internet.

## Configuração da aplicação web

As configurações são lidas de variáveis de ambiente ou do arquivo `.env`.
Variáveis definidas no ambiente têm precedência.

| Variável | Padrão | Descrição |
|---|---|---|
| `CAMERAS` | vazio | Lista JSON de câmeras; quando definida, substitui `CAMERA_SOURCE` |
| `CAMERA_CONFIG_PATH` | `.camera-config.json` | Arquivo local para câmeras cadastradas pela interface |
| `AUTH_CONFIG_PATH` | `.auth-config.json` | Arquivo local protegido para a conta criada no primeiro acesso |
| `AUTH_SESSION_SECRET_PATH` | `.auth-session-secret` | Chave local protegida para assinar sessões do navegador |
| `CAMERA_SOURCE` | `0` | Fonte de uma câmera no modo compatível (webcam, arquivo ou stream RTSP/HTTP/HTTPS) |
| `MODEL_PATH` | `models/yolo11n.pt` | Caminho dos pesos YOLO |
| `IMAGE_DIRECTORY` | `/srv/compartilhada` | Diretório local onde as capturas são salvas |
| `HOST` | `127.0.0.1` | Endereço de escuta do servidor |
| `PORT` | `8765` | Porta da aplicação web |
| `CONFIDENCE` | `0.25` | Confiança mínima das detecções (de 0 a 1) |
| `PROCESS_EVERY_N_FRAMES` | `4` | Executa inferência a cada N quadros consumidos |
| `JPEG_QUALITY` | `80` | Qualidade JPEG da transmissão e das capturas |
| `CAPTURE_COOLDOWN_SECONDS` | `1` | Intervalo mínimo entre capturas |
| `AUTH_USERNAME` | vazio | Usuário opcional para login no painel; configure junto com `AUTH_PASSWORD` |
| `AUTH_PASSWORD` | vazio | Senha opcional para login no painel; configure junto com `AUTH_USERNAME` |
| `LOG_LEVEL` | `INFO` | Nível de logging |

Para usar uma câmera RTSP, defina a fonte como `rtsp://camera.local:554/live`.
Streams de rede também podem usar `http://` ou `https://`, por exemplo
`https://camera.local:8443/video`. As URLs podem conter credenciais; proteja seu
`.env`. A aplicação não inclui essas credenciais em respostas da API, mensagens
de erro ou logs.

### Configurar várias câmeras

Defina `CAMERAS` como um array JSON. Cada entrada requer um `id` único, um nome
visível e uma fonte. Os ids aceitam somente letras, números, `-` e `_`.
`source` aceita índice de webcam, caminho de arquivo de vídeo ou URL RTSP,
HTTP ou HTTPS de um stream que o backend OpenCV consiga decodificar:

```dotenv
CAMERAS=[{"id":"entrada","name":"Entrada","source":0},{"id":"estoque","name":"Estoque","source":"./videos/estoque.mp4"},{"id":"patio","name":"Pátio","source":"rtsp://camera.local:554/live"},{"id":"doca","name":"Doca","source":"https://camera.local:8443/video"}]
```

Uma lista `CAMERAS` configurada tem precedência sobre `CAMERA_SOURCE`. Se
`CAMERAS` estiver vazia ou ausente, `CAMERA_SOURCE` continua configurando uma
câmera chamada `Câmera 1`, com id `camera-1`.

Webcams e streams RTSP/HTTP/HTTPS reconectam automaticamente com espera
progressiva de 1 segundo até o limite de 30 segundos. **Parar** interrompe
também a espera de reconexão. Arquivos de vídeo não reconectam após o fim. Para
HTTPS, o suporte a TLS depende do backend OpenCV/FFmpeg instalado; certificados
precisam ser confiáveis por esse backend.

As rotas autenticadas por HTTP Basic incluem:

| Método | Rota | Ação |
|---|---|---|
| `GET` | `/api/cameras` | Lista câmeras e status sem expor as fontes |
| `POST` | `/api/cameras` | Cadastra uma câmera USB ou stream RTSP/HTTP/HTTPS |
| `PATCH` | `/api/cameras/{id}` | Edita nome e/ou conexão de câmera cadastrada pela interface |
| `DELETE` | `/api/cameras/{id}` | Remove câmera cadastrada pela interface |
| `POST` | `/api/cameras/{id}/start` | Inicia uma câmera |
| `POST` | `/api/cameras/{id}/stop` | Para uma câmera |
| `GET` | `/api/cameras/{id}/status` | Consulta status, FPS e última detecção |
| `GET` | `/api/cameras/{id}/video` | Abre o stream MJPEG da câmera |

Ids desconhecidos retornam `404`. As rotas anteriores `/api/status`,
`/api/iniciar`, `/api/parar` e `/video` continuam disponíveis e apontam para a
primeira câmera configurada. A galeria aceita `camera_id` em `/api/imagens`;
capturas novas incluem o id no nome, e imagens antigas continuam listadas sem
filtro.

### Adicionar câmeras pela interface

Use **Adicionar câmera** no painel para cadastrar uma câmera conectada por USB
ao computador que executa o servidor ou uma câmera de rede RTSP/HTTP/HTTPS.
Informe um nome; o sistema gera automaticamente um id sequencial `camera-N`
que não colide com câmeras existentes. Para USB, informe o índice OpenCV da
câmera (normalmente `0` para a primeira); para rede, informe a URL completa do
stream. Escolha RTSP, HTTP ou HTTPS conforme o endereço da câmera; o endpoint
precisa ser um stream de vídeo compatível com OpenCV, não apenas uma página web.
A aplicação não procura dispositivos nem varre a rede automaticamente.

O cadastro é salvo no arquivo indicado por `CAMERA_CONFIG_PATH` (por padrão,
`.camera-config.json`) e carregado novamente quando o servidor reinicia. O
arquivo é excluído do Git e criado com permissões privadas no Linux/macOS;
URLs de rede com usuário e senha são armazenadas ali, portanto não compartilhe
esse arquivo. A lista e os status da API não retornam a fonte nem suas
credenciais.
Após cadastrar, inicie a câmera pelo cartão correspondente. A câmera deve ser
acessível pelo computador que hospeda o servidor; a conexão USB do navegador do
cliente não é usada.

Nos cartões das câmeras cadastradas pela interface, use **Editar** para alterar
o nome ou a conexão e **Remover** para excluí-las. Para proteger o fluxo de
captura, primeiro pare a câmera. Câmeras definidas por `CAMERAS` ou
`CAMERA_SOURCE` são somente leitura e não podem ser editadas ou removidas pelo
painel. Ao editar uma conexão de rede, a URL com credenciais nunca é exibida;
deixe o tipo como **Manter conexão atual** para preservar a conexão ou informe
uma nova URL para substituí-la. O id não pode ser alterado.

O diretório de imagens precisa existir ou ser criável pelo usuário que executa
a aplicação. Para salvar em um compartilhamento Samba, monte-o no sistema
operacional e configure `IMAGE_DIRECTORY` com o caminho desse ponto de montagem.
A aplicação web grava as capturas em subpastas por câmera e data:
`<IMAGE_DIRECTORY>/<camera_id>/AAAA/MM/DD/`. Imagens antigas organizadas
diretamente por data ou na raiz do diretório continuam aparecendo na galeria.
As variáveis `SAMBA_*` abaixo pertencem ao CLI legado.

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
