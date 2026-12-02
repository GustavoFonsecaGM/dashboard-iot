"""
Guarda o último estado da casa e da câmera, a partir das mensagens MQTT,
e monta a lista de "Atividade recente" mostrada no painel.

O cliente MQTT escreve aqui (numa thread própria) e o Flask lê daqui a cada
requisição da página. O Lock garante que as duas coisas não aconteçam ao
mesmo tempo.
"""
import math
import threading
import time
from collections import deque

import config
from interpretacao import (
    extrair_eixos,
    extrair_numero,
    interpretar_botao,
    interpretar_comando_camera,
    interpretar_payload,
    nome_do_comodo,
    nome_do_sensor,
)

METRICAS = ["temperatura", "umidade", "luminosidade"]

# Nomes alternativos de chave quando o valor vem em JSON, ex.: {"temp": 24.5}
CHAVES_DA_METRICA = {
    "temperatura": ("temperatura", "temp", "t", "temperature"),
    "umidade": ("umidade", "umid", "h", "humidity"),
    "luminosidade": ("luminosidade", "luz", "lux", "ldr", "light"),
}

# Movimentos de câmera repetidos em menos tempo que isso viram um evento só ("3 vezes")
SEGUNDOS_PARA_AGRUPAR = 5
# Depois de detectar movimento num cômodo, só avisa de novo após este tempo parado
SEGUNDOS_ENTRE_MOVIMENTOS = 30


def _novo_comodo(slug, nome):
    artigo = config.ARTIGOS.get(slug, "o")
    return {
        "nome": nome,
        "artigo": artigo,
        "ultimo": None,          # horário da última mensagem ao vivo deste cômodo
        "avisou_offline": False,
        "ultimo_movimento": None,
        "sensores": {},
        "historico": {m: deque() for m in METRICAS},
    }


def _sujeito(comodo):
    """'A garagem', 'O escritório'"""
    return f"{comodo['artigo'].capitalize()} {comodo['nome'].lower()}"


def _no(comodo):
    """'na garagem', 'no escritório'"""
    return f"n{comodo['artigo']} {comodo['nome'].lower()}"


def _ha_movimento(eixos):
    """Compara a força medida com a gravidade (1 g parado) para saber se mexeram no ESP32."""
    if not eixos or len(eixos) < 3:
        return False
    modulo = math.sqrt(sum(v * v for v in eixos.values()))
    em_ms2 = modulo > 4  # acima de ~4 só pode estar em m/s²
    if em_ms2:
        modulo /= 9.81
    base = 1.0 if modulo > 0.5 else 0.0  # alguns sensores já descontam a gravidade
    return abs(modulo - base) > config.LIMIAR_MOVIMENTO_G


def _texto_camera(comando):
    tipo = comando["tipo"]
    if tipo == "mover":
        if comando.get("joystick"):
            return "A câmera se moveu pelo joystick"
        partes = []
        if comando["dy"] > 0:
            partes.append("para cima")
        elif comando["dy"] < 0:
            partes.append("para baixo")
        if comando["dx"] > 0:
            partes.append("para a direita")
        elif comando["dx"] < 0:
            partes.append("para a esquerda")
        return "A câmera começou a se mover " + " e ".join(partes)
    if tipo == "absoluto":
        return f"A câmera foi para a {comando['descricao'].lower()}"
    if tipo == "centro":
        return "A câmera voltou para o centro" + (" (botão do joystick)" if comando.get("botao") else "")
    return None  # joystick solto não vira evento, para não encher a lista


class EstadoCasa:
    def __init__(self):
        self._lock = threading.Lock()
        self.comodos = {slug: _novo_comodo(slug, nome) for slug, nome in config.COMODOS.items()}
        # vx e vy: para onde a câmera está andando agora (-1 a 1); 0 e 0 = parada
        self.camera = {"pan": 0.0, "tilt": 0.0, "vx": 0.0, "vy": 0.0, "desde": time.time(),
                       "ultimo": None, "recebidos": 0, "historico": deque(maxlen=6)}
        self.fora_do_padrao = deque(maxlen=config.MAX_FORA_DO_PADRAO)
        self.atividade = deque(maxlen=config.MAX_ATIVIDADE)
        self.conexao = {"conectado": False, "ja_conectou": False, "mensagem": "Conectando ao broker"}
        self.total_mensagens = 0

    # ------------------------------------------------------------ conexão

    def marcar_conexao(self, conectado, mensagem):
        with self._lock:
            self.conexao["conectado"] = conectado
            self.conexao["ja_conectou"] = self.conexao["ja_conectou"] or conectado
            self.conexao["mensagem"] = mensagem

    # ------------------------------------------------------------ atividade recente

    def _evento(self, tipo, texto, agora, detalhe=None, chave=None):
        """
        Registra um evento na atividade recente. Eventos repetidos não viram linhas novas:
        com 'chave', o evento igual mais antigo sobe para o topo com o contador somado;
        sem 'chave', só junta com o evento anterior se for igual e recente.
        """
        vezes = 1
        if chave is not None:
            for antigo in list(self.atividade):
                if antigo.get("chave") == chave:
                    vezes += antigo["vezes"]
                    self.atividade.remove(antigo)
                    break
        elif self.atividade:
            topo = self.atividade[0]
            if topo["tipo"] == tipo and topo["texto"] == texto and agora - topo["ts"] < SEGUNDOS_PARA_AGRUPAR:
                vezes += topo["vezes"]
                self.atividade.popleft()
        self.atividade.appendleft({"tipo": tipo, "texto": texto, "detalhe": detalhe,
                                   "ts": agora, "vezes": vezes, "chave": chave})

    def _verificar_offline(self, agora):
        for comodo in self.comodos.values():
            if (comodo["ultimo"] is not None and not comodo["avisou_offline"]
                    and agora - comodo["ultimo"] > config.SEGUNDOS_PARA_OFFLINE):
                comodo["avisou_offline"] = True
                self._evento("comodo", f"{_sujeito(comodo)} parou de enviar dados", agora)

    # ------------------------------------------------------------ mensagens

    def registrar(self, topico, payload, retida=False, agora=None):
        """Recebe uma mensagem do broker. Devolve o motivo se ela ficou fora do padrão."""
        agora = agora or time.time()
        prefixo = config.PREFIXO + "/"
        relativo = topico[len(prefixo):] if topico.startswith(prefixo) else topico
        partes = relativo.split("/")
        texto = payload.decode("utf-8", errors="replace").strip()[:200]
        valor = interpretar_payload(payload)

        with self._lock:
            self.total_mensagens += 1
            self._verificar_offline(agora)
            if partes[0] == "casa":
                motivo = self._registrar_sensor(partes, valor, texto, retida, agora)
            elif partes[0] == "camera":
                motivo = self._registrar_camera(partes[1:], valor, texto, agora)
            else:
                motivo = "Tópico fora de casa/ e camera/"
            if motivo:
                self._guardar_fora_do_padrao(relativo, texto, motivo, agora)
            return motivo

    def _guardar_fora_do_padrao(self, topico, texto, motivo, agora):
        # Se um ESP32 publica errado a cada 2 s, a lista não enche de linhas iguais:
        # a mensagem repetida sobe para o topo e ganha um contador.
        vezes = 1
        for antiga in list(self.fora_do_padrao):
            if antiga["topico"] == topico and antiga["motivo"] == motivo:
                vezes += antiga["vezes"]
                self.fora_do_padrao.remove(antiga)
                break
        self.fora_do_padrao.appendleft(
            {"topico": topico, "payload": texto, "motivo": motivo, "ts": agora, "vezes": vezes})
        detalhe = f"{topico} = {texto}" if texto else topico
        self._evento("fora", motivo, agora, detalhe=detalhe, chave=("fora", topico, motivo))

    def _registrar_sensor(self, partes, valor, texto, retida, agora):
        if len(partes) != 4 or partes[2] != "sensor":
            return "Tópico fora do formato casa/{cômodo}/sensor/{tipo}"

        slug = nome_do_comodo(partes[1])
        if slug not in self.comodos:
            return f"Mensagem de um cômodo que não existe: {partes[1]}"
        comodo = self.comodos[slug]
        if not retida:
            if comodo["ultimo"] is None:
                self._evento("comodo", f"{_sujeito(comodo)} começou a enviar dados", agora)
            elif comodo["avisou_offline"]:
                self._evento("comodo", f"{_sujeito(comodo)} voltou a enviar dados", agora)
            comodo["avisou_offline"] = False
            comodo["ultimo"] = agora  # qualquer mensagem prova que o cômodo está vivo

        sensor = nome_do_sensor(partes[3])
        if sensor not in config.SENSORES and sensor not in config.SENSORES_EXTRAS:
            return f"Sensor desconhecido {_no(comodo)}: {partes[3]}"

        if sensor in METRICAS:
            interpretado = extrair_numero(valor, CHAVES_DA_METRICA[sensor])
        elif sensor == "acelerometro":
            interpretado = extrair_eixos(valor)
        else:  # botao
            interpretado = interpretar_botao(valor)

        anterior = comodo["sensores"].get(sensor, {})
        leitura = {"valor": interpretado, "texto": texto, "ts": agora, "retida": retida}
        if sensor == "botao":
            leitura["ultimo_pressionado"] = anterior.get("ultimo_pressionado")
            if interpretado and not retida:
                leitura["ultimo_pressionado"] = agora
                self._evento("botao", f"Botão pressionado {_no(comodo)}", agora)
        comodo["sensores"][sensor] = leitura

        if sensor == "acelerometro" and not retida and _ha_movimento(interpretado):
            ultimo = comodo["ultimo_movimento"]
            if ultimo is None or agora - ultimo > SEGUNDOS_ENTRE_MOVIMENTOS:
                self._evento("movimento", f"Movimento detectado {_no(comodo)}", agora)
            comodo["ultimo_movimento"] = agora

        if sensor in METRICAS and interpretado is not None and not retida:
            self._guardar_historico(comodo["historico"][sensor], agora, interpretado)

        if interpretado is None:
            return f"Valor não reconhecido de {sensor} {_no(comodo)}"
        return None

    @staticmethod
    def _guardar_historico(historico, agora, valor):
        # No máximo um ponto por segundo, mesmo que o ESP32 publique mais rápido
        if historico and agora - historico[-1][0] < 1.0:
            historico[-1] = (agora, valor)
        else:
            historico.append((agora, valor))
        limite = agora - config.JANELA_GRAFICO
        while historico and historico[0][0] < limite:
            historico.popleft()

    def _andar_camera(self, agora):
        """Move a câmera pelo tempo que passou desde a última conta, se ela estiver andando."""
        cam = self.camera
        passou = max(0.0, agora - cam["desde"])
        cam["desde"] = agora
        if cam["vx"] or cam["vy"]:
            cam["pan"] += cam["vx"] * config.VELOCIDADE_CAMERA * passou
            cam["tilt"] += cam["vy"] * config.VELOCIDADE_CAMERA * passou
            cam["pan"] = max(-config.PAN_LIMITE, min(config.PAN_LIMITE, cam["pan"]))
            cam["tilt"] = max(-config.TILT_LIMITE, min(config.TILT_LIMITE, cam["tilt"]))

    def _registrar_camera(self, subtopico, valor, texto, agora):
        cam = self.camera
        self._andar_camera(agora)  # fecha o movimento anterior antes de aplicar o novo comando
        comando = interpretar_comando_camera(subtopico, valor)
        cam["recebidos"] += 1
        cam["ultimo"] = agora
        if comando is None:
            cam["historico"].appendleft(
                {"descricao": "Comando não reconhecido", "texto": texto, "ts": agora, "valido": False})
            return "Comando de câmera não reconhecido"

        tipo = comando["tipo"]
        if tipo == "mover":
            # A mensagem só chega quando o joystick muda: a câmera anda até chegar o "centro"
            cam["vx"] = max(-1.0, min(1.0, comando["dx"]))
            cam["vy"] = max(-1.0, min(1.0, comando["dy"]))
        elif tipo == "parado":
            cam["vx"] = cam["vy"] = 0.0
        elif tipo == "absoluto":
            cam["vx"] = cam["vy"] = 0.0
            cam["pan"] = comando.get("pan", cam["pan"])
            cam["tilt"] = comando.get("tilt", cam["tilt"])
        elif tipo == "centro":
            cam["vx"] = cam["vy"] = 0.0
            cam["pan"], cam["tilt"] = 0.0, 0.0

        cam["pan"] = max(-config.PAN_LIMITE, min(config.PAN_LIMITE, cam["pan"]))
        cam["tilt"] = max(-config.TILT_LIMITE, min(config.TILT_LIMITE, cam["tilt"]))
        cam["historico"].appendleft(
            {"descricao": comando["descricao"], "texto": texto, "ts": agora, "valido": True})

        frase = _texto_camera(comando)
        if frase:
            self._evento("camera", frase, agora)
        return None

    # ------------------------------------------------------------ para a página

    def instantaneo(self, metrica="temperatura"):
        """Tudo que a página precisa, em formato JSON."""
        if metrica not in METRICAS:
            metrica = "temperatura"
        agora = time.time()
        with self._lock:
            self._verificar_offline(agora)
            self._andar_camera(agora)
            comodos = []
            for slug, c in self.comodos.items():
                comodos.append({
                    "slug": slug,
                    "nome": c["nome"],
                    "ultimo": c["ultimo"],
                    "sensores": {nome: dict(leitura) for nome, leitura in c["sensores"].items()},
                    "historico": [[round(t, 2), v] for t, v in c["historico"][metrica]],
                })
            cam = self.camera
            return {
                "agora": agora,
                "metrica": metrica,
                "conexao": dict(self.conexao),
                "total_mensagens": self.total_mensagens,
                "comodos": comodos,
                "camera": {
                    "pan": cam["pan"], "tilt": cam["tilt"], "vx": cam["vx"], "vy": cam["vy"],
                    "ultimo": cam["ultimo"], "recebidos": cam["recebidos"],
                    "historico": [dict(h) for h in cam["historico"]],
                },
                "atividade": [{k: v for k, v in e.items() if k != "chave"} for e in self.atividade],
                "fora_do_padrao": [dict(m) for m in self.fora_do_padrao],
                "config": {
                    "broker": f"{config.BROKER_HOST}:{config.BROKER_PORTA}",
                    "prefixo": config.PREFIXO,
                    "modo": config.MODO_ASSINATURA,
                    "segundos_offline": config.SEGUNDOS_PARA_OFFLINE,
                    "janela": config.JANELA_GRAFICO,
                    "unidades": config.UNIDADES,
                    "temperatura_alta": config.TEMPERATURA_ALTA,
                    "pan_limite": config.PAN_LIMITE,
                    "tilt_limite": config.TILT_LIMITE,
                },
            }
