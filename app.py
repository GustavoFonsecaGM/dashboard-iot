"""
Dashboard da casa: assina os tópicos no broker e serve a página web.

Rodar:  python app.py
Abrir:  http://localhost:5000  (ou http://<ip-do-raspberry>:5000 de outro computador)
"""
import logging

import paho.mqtt.client as mqtt
from flask import Flask, jsonify, render_template, request

import config
from estado import EstadoCasa

logging.basicConfig(level=logging.INFO, format="%(asctime)s  %(message)s", datefmt="%H:%M:%S")
logging.getLogger("werkzeug").setLevel(logging.WARNING)  # não mostra cada requisição da página
log = logging.getLogger("dashboard")

estado = EstadoCasa()
app = Flask(__name__)


# ---------------------------------------------------------------- MQTT

def topicos_para_assinar():
    p = config.PREFIXO
    if config.MODO_ASSINATURA == "explicito":
        topicos = [f"{p}/casa/{c}/sensor/{s}" for c in config.COMODOS for s in config.SENSORES]
        topicos.append(f"{p}/camera/movimento")
        return topicos
    return [f"{p}/casa/+/sensor/+", f"{p}/camera/#"]


def ao_conectar(cliente, userdata, flags, reason_code, properties):
    if reason_code.is_failure:
        estado.marcar_conexao(False, f"O broker recusou a conexão ({reason_code})")
        log.error("Broker recusou a conexão: %s", reason_code)
        return
    # Assina de novo a cada conexão, assim volta a funcionar sozinho depois de uma queda
    topicos = topicos_para_assinar()
    cliente.subscribe([(t, 0) for t in topicos])
    estado.marcar_conexao(True, "Conectado ao broker")
    log.info("Conectado a %s:%s", config.BROKER_HOST, config.BROKER_PORTA)
    for t in topicos[:4]:
        log.info("  assinando %s", t)
    if len(topicos) > 4:
        log.info("  ... e mais %d tópicos", len(topicos) - 4)


def ao_desconectar(cliente, userdata, flags, reason_code, properties):
    estado.marcar_conexao(False, "Sem conexão com o broker. Tentando de novo...")
    log.warning("Desconectado do broker (%s). Tentando reconectar...", reason_code)


def ao_falhar_conexao(cliente, userdata):
    estado.marcar_conexao(False, "Não foi possível conectar ao broker. Tentando de novo...")
    log.warning("Não consegui conectar em %s:%s. Tentando de novo... "
                "(se persistir, a rede pode estar bloqueando a porta)", config.BROKER_HOST, config.BROKER_PORTA)


def ao_receber(cliente, userdata, msg):
    motivo = estado.registrar(msg.topic, msg.payload, retida=msg.retain)
    if motivo:
        log.warning("Fora do padrão: %s  (%s = %r)", motivo, msg.topic, msg.payload[:60])


def iniciar_mqtt():
    cliente = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, client_id=config.CLIENT_ID)
    cliente.on_connect = ao_conectar
    cliente.on_disconnect = ao_desconectar
    cliente.on_connect_fail = ao_falhar_conexao
    cliente.on_message = ao_receber
    if config.USAR_TLS:
        cliente.tls_set()
    if config.MQTT_USUARIO:
        cliente.username_pw_set(config.MQTT_USUARIO, config.MQTT_SENHA)
    cliente.reconnect_delay_set(min_delay=1, max_delay=15)
    # connect_async + loop_start: conecta em segundo plano e reconecta sozinho se cair
    cliente.connect_async(config.BROKER_HOST, config.BROKER_PORTA, keepalive=30)
    cliente.loop_start()
    log.info("Conectando a %s:%s como %s", config.BROKER_HOST, config.BROKER_PORTA, config.CLIENT_ID)
    return cliente


# ---------------------------------------------------------------- Web

@app.route("/")
def pagina():
    return render_template("index.html")


@app.route("/api/estado")
def api_estado():
    return jsonify(estado.instantaneo(request.args.get("metrica", "temperatura")))


if __name__ == "__main__":
    iniciar_mqtt()
    log.info("Dashboard em http://localhost:%s  (outros computadores: http://<ip-desta-maquina>:%s)",
             config.PORTA_WEB, config.PORTA_WEB)
    app.run(host="0.0.0.0", port=config.PORTA_WEB, debug=False, threaded=True)
