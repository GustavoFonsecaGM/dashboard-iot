# Dashboard da casa (projeto IoT com MQTT)

Parte do dashboard do projeto IoT com ESP32, Raspberry Pi e HiveMQ. O Raspberry Pi assina os
tópicos no broker, guarda o último valor de cada sensor e serve uma página web que mostra:

- um cartão por cômodo com temperatura, umidade, luminosidade e a linha dos últimos 5 minutos,
  dizendo se ele está enviando dados agora ou está sem sinal;
- a simulação da câmera: um enquadramento que se move conforme os comandos do joystick, com a
  posição horizontal e vertical;
- a atividade recente: cômodos que começam, param ou voltam a enviar dados, comandos da câmera,
  movimento no acelerômetro, botão pressionado e mensagens que chegaram fora do padrão;
- uma tabela com as leituras atuais, incluindo o acelerômetro (x, y, z);
- botão para alternar entre tema escuro e claro (a escolha fica salva no navegador).

## Arquivos

```
app.py              servidor: conecta no broker (MQTT) e entrega a página e os dados (Flask)
estado.py           guarda o estado da casa e da câmera e monta a atividade recente
interpretacao.py    entende os vários formatos que os grupos podem mandar
config.py           broker, prefixo, cômodos, unidades e limites da câmera
simulador.py        finge ser os ESP32 e o joystick, para testar sem os outros grupos
templates/          página HTML
static/             CSS, JavaScript e fontes (funciona sem internet no navegador)
requirements.txt    bibliotecas Python necessárias
```

## Rodar no seu computador

Na pasta do projeto, no terminal:

```bash
sudo apt install python3-venv      # suporte a ambiente virtual (só na primeira vez)
python3 -m venv .venv              # cria um ambiente isolado para as bibliotecas do projeto
source .venv/bin/activate          # ativa o ambiente; o terminal passa a mostrar "(.venv)"
pip install -r requirements.txt    # instala Flask e paho-mqtt dentro do ambiente
python app.py                      # liga o dashboard
```

Abra **http://localhost:5000** no navegador. Para desligar, aperte `Ctrl+C` no terminal.

Toda vez que abrir um terminal novo, rode `source .venv/bin/activate` antes de `python app.py`.

## Testar sem os outros grupos

Com o dashboard ligado, abra **outro terminal** na mesma pasta:

```bash
source .venv/bin/activate
python simulador.py                 # 5 cômodos + câmera
python simulador.py --com-erros     # também manda mensagens fora do padrão
python simulador.py --comodos sala quarto --camera direcao
```

Atenção: o simulador publica no broker de verdade, com o prefixo da turma. Os outros grupos (e
o dashboard do Pi) também vão ver esses dados. Para testar sem atrapalhar ninguém, use um
prefixo só seu nos dois terminais:

```bash
MQTT_PREFIXO=teste-gustavo python app.py
MQTT_PREFIXO=teste-gustavo python simulador.py
```

**Desligue o simulador antes da apresentação.**

## Rodar no Raspberry Pi

```bash
git clone https://github.com/SEU-USUARIO/SEU-REPOSITORIO.git
cd SEU-REPOSITORIO
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
python app.py
```

Para abrir o dashboard de outro computador na mesma rede:

```bash
hostname -I     # mostra o IP do Pi, por exemplo 192.168.0.42
```

e acesse `http://192.168.0.42:5000`. No projetor, aperte `F11` para tela cheia.

Para o dashboard continuar rodando depois de fechar o SSH:

```bash
nohup python app.py > dashboard.log 2>&1 &   # roda em segundo plano e grava o log em dashboard.log
tail -f dashboard.log                         # acompanha o log (Ctrl+C só sai da visualização)
pkill -f app.py                               # desliga o dashboard
```

## Configuração

Tudo fica em `config.py`. Também dá para trocar sem editar o código, usando variáveis de ambiente
antes do comando (por exemplo `MQTT_PORTA=8883 MQTT_TLS=1 python app.py`):

| Variável | Padrão | Para que serve |
|---|---|---|
| `MQTT_HOST` | `broker.hivemq.com` | endereço do broker |
| `MQTT_PORTA` | `1883` | porta do broker (`8883` se usar TLS) |
| `MQTT_TLS` | `0` | `1` liga a conexão criptografada |
| `MQTT_USUARIO`, `MQTT_SENHA` | vazio | só para broker privado (HiveMQ Cloud) |
| `MQTT_PREFIXO` | o UUID da turma | prefixo antes de `casa/` e `camera/` |
| `MODO_ASSINATURA` | `coringa` | `explicito` assina só os tópicos exatos do enunciado |
| `SEGUNDOS_PARA_OFFLINE` | `15` | tempo sem mensagem até o cômodo aparecer "sem sinal" |
| `TEMPERATURA_ALTA` | `26` | a partir desta temperatura o valor do cartão fica laranja |
| `PORTA_WEB` | `5000` | porta da página |

**Tópicos assinados.** No modo `coringa` (padrão) o dashboard assina
`{prefixo}/casa/+/sensor/+` e `{prefixo}/camera/#`. O `+` aceita exatamente um nível, então
só chegam tópicos no formato do enunciado (`casa/{cômodo}/sensor/{tipo}`). O que vier com
cômodo ou sensor desconhecido aparece na atividade recente (marcado como "Fora do padrão",
com o tópico e o conteúdo), em vez de sumir sem aviso.

**Se a porta 1883 estiver bloqueada na rede**, use a 8883 com TLS:
`MQTT_PORTA=8883 MQTT_TLS=1 python app.py`.

**Unidade da luminosidade.** Está vazia em `UNIDADES` porque cada grupo pode mandar lux,
porcentagem ou a leitura bruta do sensor. Quando souberem, preencham em `config.py` (por
exemplo `"lx"`).

**Movimento no acelerômetro.** O dashboard compara a força medida com a gravidade (1 g com o
ESP32 parado). Uma diferença maior que `LIMIAR_MOVIMENTO_G` (0,2 g) registra "Movimento
detectado" na atividade recente, no máximo uma vez a cada 30 segundos por cômodo. Funciona
com valores em g ou em m/s².

## Formatos que o dashboard entende

Os cômodos esperados são `sala`, `cozinha`, `quarto`, `escritorio` e `garagem`. Maiúsculas,
acentos e espaços não atrapalham (`Escritório` e `Sala de Estar` também funcionam), e alguns
apelidos são aceitos (`garage`, `temp`, `luz`...; a lista fica em `config.py`).

| Sensor | Exemplos aceitos |
|---|---|
| temperatura, umidade, luminosidade | `24.5`, `24,5`, `"24.5 C"`, `{"temperatura": 24.5}`, `{"valor": 24.5}` |
| acelerometro | `{"x": 0.01, "y": -0.02, "z": 0.98}`, `{"ax": ..., "ay": ..., "az": ...}`, `[0.01, -0.02, 0.98]`, `"0.01,-0.02,0.98"` |
| botao (fora do enunciado) | `1`/`0`, `true`/`false`, `pressionado`/`solto` |

Comandos da câmera em `camera/movimento`:

| Formato | Efeito |
|---|---|
| `cima`, `baixo`, `esquerda`, `direita` (também `up`, `left`, `cima_direita`...) | move 10° na direção |
| `centro` / `reset` | volta para o centro |
| `{"x": 0.6, "y": -0.2}` | eixos do joystick, de -1 a 1 ou leitura do ADC (0–1023, 0–4095) |
| `{"pan": 30, "tilt": -10}` ou `{"horizontal": 30, "vertical": -10}` | posição em graus (horizontal de -90 a 90, vertical de -45 a 45) |
| `{"direcao": "cima"}` | o mesmo que o texto `cima` |

Se "cima" no joystick mover a câmera para baixo, rode com `INVERTER_Y=1`.

## Problemas comuns

- **"Conectando ao broker" não sai.** A rede pode estar bloqueando a porta 1883. Tente a 8883 com TLS
  (veja acima) ou use o hotspot do celular.
- **Um cômodo fica em "Aguardando o primeiro dado".** Abra o
  [cliente web da HiveMQ](https://www.hivemq.com/demos/websocket-client/), conecte em
  `broker.hivemq.com` e assine `618ace3a-3707-4de4-818b-e68b0b95fa9e/#`. Se a mensagem do grupo
  aparecer lá mas não no dashboard, procure por "Fora do padrão" na atividade recente. Se nem aparecer lá, o
  problema está no ESP32 ou na rede dele. Nunca assine só `#` nesse broker, porque chega o
  tráfego do mundo inteiro.
- **Um valor aparece em cinza logo que o dashboard liga.** Algum grupo publicou com `retain`:
  o broker guardou a última mensagem, que pode ser antiga. O valor fica cinza até chegar um dado novo.
- **A página mostra "O servidor do dashboard não está respondendo".** O `app.py` parou. Veja o
  erro no terminal e rode de novo.

## Subir para o GitHub

Primeiro crie um repositório **vazio** no GitHub (sem README nem .gitignore). Depois, na pasta do
projeto:

```bash
git init                         # transforma a pasta num repositório Git
git add .                        # prepara todos os arquivos para o commit (o .gitignore deixa a .venv de fora)
git commit -m "Dashboard do projeto IoT"   # salva uma versão dos arquivos no histórico
git branch -M main               # dá o nome "main" ao ramo principal
git remote add origin https://github.com/SEU-USUARIO/SEU-REPOSITORIO.git   # liga a pasta ao repositório no GitHub
git push -u origin main          # envia os commits; o -u faz os próximos envios serem só "git push"
```

O GitHub não aceita a senha da conta no terminal. Quando ele pedir a senha, use um token de
acesso pessoal (Settings → Developer settings → Personal access tokens).

Depois de mudar alguma coisa:

```bash
git add .
git commit -m "Descreva o que mudou"
git push
```

No Raspberry Pi, para pegar a versão nova: `git pull` dentro da pasta do projeto.

## Créditos

As fontes IBM Plex Sans e IBM Plex Mono ficam em `static/fontes` e são distribuídas sob a SIL
Open Font License (veja o arquivo de licença na mesma pasta).
