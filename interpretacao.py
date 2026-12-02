"""
Funções que transformam o que chega do broker em dados que o dashboard entende.

Os grupos podem mandar os valores de jeitos diferentes ("24.5", "24,5",
{"temperatura": 24.5}, "x:0.1 y:0.2 z:9.8"...). Estas funções aceitam todos
esses formatos para que um detalhe de formato não deixe um card vazio.
"""
import json
import math
import re
import unicodedata

import config

NUMERO = re.compile(r"[-+]?\d+(?:[.,]\d+)?(?:[eE][-+]?\d+)?")


def normalizar(nome):
    """'Sala de Estar' -> 'sala_de_estar'; 'Escritório' -> 'escritorio'."""
    sem_acento = unicodedata.normalize("NFKD", str(nome)).encode("ascii", "ignore").decode()
    return re.sub(r"[\s\-]+", "_", sem_acento.strip().lower())


def nome_do_comodo(trecho):
    slug = normalizar(trecho)
    return config.APELIDOS_COMODOS.get(slug, slug)


def nome_do_sensor(trecho):
    slug = normalizar(trecho)
    return config.APELIDOS_SENSORES.get(slug, slug)


def interpretar_payload(bruto):
    """Converte os bytes recebidos em número, objeto JSON ou texto."""
    texto = bruto.decode("utf-8", errors="replace").strip()
    if not texto:
        return ""
    try:
        return json.loads(texto)
    except ValueError:
        pass
    try:
        return float(texto.replace(",", "."))  # aceita vírgula decimal: "24,5"
    except ValueError:
        return texto


def _numero_valido(valor):
    return math.isfinite(valor) if isinstance(valor, float) else True


def extrair_numero(valor, chaves=()):
    """Acha um número dentro do valor recebido, seja ele qual for."""
    if isinstance(valor, bool):
        return float(valor)
    if isinstance(valor, (int, float)):
        return float(valor) if _numero_valido(valor) else None
    if isinstance(valor, dict):
        por_nome = {normalizar(k): v for k, v in valor.items()}
        for chave in (*chaves, "valor", "value", "v"):
            if chave in por_nome:
                numero = extrair_numero(por_nome[chave])
                if numero is not None:
                    return numero
        for item in valor.values():
            numero = extrair_numero(item)
            if numero is not None:
                return numero
        return None
    if isinstance(valor, list):
        for item in valor:
            numero = extrair_numero(item)
            if numero is not None:
                return numero
        return None
    if isinstance(valor, str):
        achado = NUMERO.search(valor)
        if achado:
            return float(achado.group().replace(",", "."))
    return None


def extrair_eixos(valor):
    """Retorna {'x': .., 'y': .., 'z': ..} a partir de JSON, lista ou texto."""
    if isinstance(valor, dict):
        por_nome = {normalizar(k): v for k, v in valor.items()}
        eixos = {}
        for eixo in "xyz":
            candidatos = (eixo, f"a{eixo}", f"acc{eixo}", f"acc_{eixo}", f"accel{eixo}",
                          f"accel_{eixo}", f"acel{eixo}", f"acel_{eixo}", f"eixo_{eixo}")
            for chave in candidatos:
                if chave in por_nome:
                    numero = extrair_numero(por_nome[chave])
                    if numero is not None:
                        eixos[eixo] = numero
                        break
        if eixos:
            return eixos
        for item in valor.values():  # JSON aninhado: {"acelerometro": {"x": ...}}
            if isinstance(item, (dict, list)):
                aninhado = extrair_eixos(item)
                if aninhado:
                    return aninhado
        return None
    if isinstance(valor, list):
        numeros = [extrair_numero(item) for item in valor]
        numeros = [n for n in numeros if n is not None]
        if len(numeros) >= 3:
            return dict(zip("xyz", numeros[:3]))
        return None
    if isinstance(valor, str):
        numeros = [float(n.replace(",", ".")) for n in NUMERO.findall(valor)]
        if len(numeros) >= 3:
            return dict(zip("xyz", numeros[:3]))
    return None


VERDADEIROS = {"1", "true", "on", "high", "sim", "pressionado", "apertado", "pressed", "clicado"}
FALSOS = {"0", "false", "off", "low", "nao", "solto", "liberado", "released"}


def interpretar_botao(valor):
    """True = pressionado, False = solto, None = não deu para entender."""
    if isinstance(valor, bool):
        return valor
    if isinstance(valor, (int, float)):
        return valor != 0
    if isinstance(valor, dict):
        numero = extrair_numero(valor, ("botao", "estado", "pressionado", "state"))
        return None if numero is None else numero != 0
    if isinstance(valor, str):
        texto = normalizar(valor)
        if texto in VERDADEIROS:
            return True
        if texto in FALSOS:
            return False
    return None


# ---------------------------------------------------------------- Câmera

DIRECOES = {
    "cima": (0, 1), "up": (0, 1), "norte": (0, 1),
    "baixo": (0, -1), "down": (0, -1), "sul": (0, -1),
    "esquerda": (-1, 0), "esq": (-1, 0), "left": (-1, 0), "oeste": (-1, 0),
    "direita": (1, 0), "dir": (1, 0), "right": (1, 0), "leste": (1, 0),
}
# "centro" é o joystick solto (a alavanca voltou ao meio): a câmera para onde está
PARADO = {"centro", "center", "meio", "parar", "stop", "parado", "neutro", "idle", "nenhum", "none", "solto"}
# O botão do joystick traz a câmera de volta para o centro (também aceita "reset")
BOTAO = {"botao", "button", "clique", "click", "sw"}
CENTRALIZAR = BOTAO | {"centralizar", "reset", "home", "origem", "inicio"}

NOMES_DIRECAO = {(0, 1): "cima", (0, -1): "baixo", (-1, 0): "esquerda", (1, 0): "direita"}


# A câmera pode receber "horizontal"/"vertical" no lugar de "pan"/"tilt"
APELIDOS_EIXO = {"horizontal": "pan", "vertical": "tilt"}


def _descrever_posicao(eixos):
    nomes = {"pan": "horizontal", "tilt": "vertical"}
    partes = [f"{nomes[eixo]} {_br(eixos[eixo], 0, True)}°" for eixo in ("pan", "tilt") if eixo in eixos]
    return "Posição " + ", ".join(partes)


def _br(numero, casas=0, sinal=False):
    """Formata número no padrão brasileiro: 0.6 -> '0,60'."""
    texto = f"{numero:{'+' if sinal else ''}.{casas}f}"
    return texto.replace(".", ",").replace("-", "−")


def _eixo_do_joystick(valor):
    """Leva a leitura do joystick para a faixa -1..1, seja qual for o conversor usado."""
    if abs(valor) <= 1:
        return valor
    if 0 <= valor <= 1023:      # ADC de 10 bits (MCP3008)
        return (valor - 511.5) / 511.5
    if 0 <= valor <= 4095:      # ADC de 12 bits
        return (valor - 2047.5) / 2047.5
    if 0 <= valor <= 65535:     # ADC de 16 bits (ADS1115)
        return (valor - 32767.5) / 32767.5
    return max(-1.0, min(1.0, valor / 100))  # faixa -100..100


def _comando_por_texto(texto):
    chave = normalizar(texto)
    if chave in BOTAO:
        return {"tipo": "centro", "botao": True, "descricao": "Botão (voltar ao centro)"}
    if chave in CENTRALIZAR:
        return {"tipo": "centro", "descricao": "Voltar ao centro"}
    if chave in PARADO:
        return {"tipo": "parado", "descricao": "Joystick solto"}
    dx = dy = 0
    reconhecidas = []
    for parte in chave.split("_"):  # aceita "cima_direita", "para_cima", "up-left"...
        if parte in DIRECOES:
            mx, my = DIRECOES[parte]
            dx += mx
            dy += my
            reconhecidas.append(NOMES_DIRECAO[(mx, my)])
    if reconhecidas:
        return {"tipo": "mover", "dx": dx, "dy": dy,
                "descricao": " e ".join(reconhecidas).capitalize()}
    return None


def interpretar_comando_camera(subtopico, valor):
    """
    Entende o comando do joystick. Formatos aceitos:
      texto:  "cima", "baixo", "esquerda", "direita", "cima_direita" (começa a mover),
              "centro" (joystick solto: para), "botao" (volta a câmera para o centro)
      JSON:   {"x": 0.6, "y": -0.2}         eixos do joystick (-1..1 ou leitura do ADC)
              {"pan": 30, "tilt": -10}      posição em graus (também "horizontal"/"vertical")
              {"direcao": "cima"}           texto dentro do JSON
      tópico: camera/pan ou camera/tilt (ou camera/horizontal, camera/vertical) com um número
    """
    ultimo = normalizar(subtopico[-1]) if subtopico else ""
    numero = extrair_numero(valor) if not isinstance(valor, (dict, list)) else None
    ultimo = APELIDOS_EIXO.get(ultimo, ultimo)
    if ultimo in ("pan", "tilt") and numero is not None:
        return {"tipo": "absoluto", ultimo: numero, "descricao": _descrever_posicao({ultimo: numero})}

    if isinstance(valor, dict):
        por_nome = {normalizar(k): v for k, v in valor.items()}
        absoluto = {}
        for chave, conteudo in por_nome.items():
            eixo = APELIDOS_EIXO.get(chave, chave)
            if eixo in ("pan", "tilt"):
                numero = extrair_numero(conteudo)
                if numero is not None:
                    absoluto[eixo] = numero
        if absoluto:
            return {"tipo": "absoluto", **absoluto, "descricao": _descrever_posicao(absoluto)}

        for chave in ("direcao", "direction", "comando", "cmd", "acao", "movimento", "dir"):
            if chave in por_nome and isinstance(por_nome[chave], str):
                comando = _comando_por_texto(por_nome[chave])
                if comando:
                    return comando

        if "x" in por_nome or "y" in por_nome:
            x = extrair_numero(por_nome.get("x", 0)) or 0.0
            y = extrair_numero(por_nome.get("y", 0)) or 0.0
            x, y = _eixo_do_joystick(x), _eixo_do_joystick(y)
            if config.INVERTER_Y:
                y = -y
            x = 0.0 if abs(x) < config.ZONA_MORTA else x
            y = 0.0 if abs(y) < config.ZONA_MORTA else y
            if x == 0 and y == 0:
                return {"tipo": "parado", "descricao": "Joystick no centro"}
            return {"tipo": "mover", "dx": x, "dy": y, "joystick": True,
                    "descricao": f"Joystick em x {_br(x, 2, True)} e y {_br(y, 2, True)}"}
        return None

    if isinstance(valor, str):
        return _comando_por_texto(valor)
    return None
