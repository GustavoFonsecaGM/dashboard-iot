"""
Simulador: finge ser os 5 ESP32 e o Raspberry Pi do joystick, publicando no
mesmo broker e com o mesmo prefixo do dashboard. Serve para testar o dashboard
sem depender dos outros grupos.

Exemplos:
  python simulador.py                       # todos os cômodos + câmera
  python simulador.py --comodos sala quarto # só alguns cômodos
  python simulador.py --com-erros           # inclui mensagens fora do padrão
  python simulador.py --camera nenhum       # sem joystick
"""
import argparse
import json
import math
import random
import secrets
import time

import paho.mqtt.client as mqtt

import config

# temperatura base (°C), umidade base (%), luminosidade base de cada cômodo
BASES = {
    "sala": (24.0, 55, 650),
    "cozinha": (26.5, 62, 820),
    "quarto": (22.5, 50, 180),
    "escritorio": (23.5, 45, 540),
    "garagem": (21.0, 68, 90),
}

# Igual ao joystick do grupo: manda a direção quando empurra e "centro" quando solta
DIRECOES = ["cima", "baixo", "esquerda", "direita"]

# Mensagens que os grupos poderiam mandar errado, para ver o painel "Fora do padrão"
ERROS = [
    ("casa/Sala/sensor/temperatura", "24,7"),            # o dashboard corrige sozinho
    ("casa/Cozinha/sensor/luminosidade", "lux: 900"),    # maiúscula e texto junto: também aceito
    ("casa/varanda/sensor/temperatura", "25.0"),         # cômodo desconhecido
    ("casa/sala/sensor/pressao", "1013"),                # sensor desconhecido
    ("casa/quarto/sensor/umidade", "molhado"),           # valor que não é número
    ("camera/movimento", "girar"),                       # comando de câmera desconhecido
]


def publicar(cliente, topico_relativo, conteudo):
    cliente.publish(f"{config.PREFIXO}/{topico_relativo}", conteudo, qos=0)


def main():
    parser = argparse.ArgumentParser(description="Simula os ESP32 e o joystick da turma.")
    parser.add_argument("--intervalo", type=float, default=2.0,
                        help="segundos entre leituras de cada cômodo (padrão: 2)")
    parser.add_argument("--comodos", nargs="+", default=list(BASES), choices=list(BASES),
                        help="quais cômodos simular (padrão: todos)")
    parser.add_argument("--camera", choices=["direcao", "joystick", "posicao", "misto", "nenhum"],
                        default="direcao",
                        help="formato dos comandos da câmera (padrão: direcao, igual ao grupo do joystick)")
    parser.add_argument("--com-erros", action="store_true",
                        help="publica de vez em quando mensagens fora do padrão")
    args = parser.parse_args()

    cliente = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2,
                          client_id=f"simulador-{config.PREFIXO[:8]}-{secrets.token_hex(3)}")
    if config.USAR_TLS:
        cliente.tls_set()
    if config.MQTT_USUARIO:
        cliente.username_pw_set(config.MQTT_USUARIO, config.MQTT_SENHA)
    cliente.connect(config.BROKER_HOST, config.BROKER_PORTA, keepalive=30)
    cliente.loop_start()
    print(f"Simulador conectado a {config.BROKER_HOST}:{config.BROKER_PORTA}")
    print(f"Publicando em {config.PREFIXO}/casa/... e {config.PREFIXO}/camera/...  (Ctrl+C para parar)")

    temperaturas = {c: BASES[c][0] for c in args.comodos}
    inicio = time.time()
    proxima_leitura = time.time()
    proxima_camera = time.time() + 1
    soltar_em = None          # quando o joystick simulado vai ser solto
    formato_segurado = None
    proximo_erro = time.time() + 6

    try:
        while True:
            agora = time.time()
            if agora >= proxima_leitura:
                publicar_leituras(cliente, args, temperaturas, inicio, agora)
                proxima_leitura = agora + args.intervalo

            if args.camera != "nenhum":
                if soltar_em and agora >= soltar_em:
                    conteudo = json.dumps({"x": 0, "y": 0}) if formato_segurado == "joystick" else "centro"
                    publicar(cliente, "camera/movimento", conteudo)
                    print(f"camera/movimento  {conteudo}  (joystick solto)")
                    soltar_em = None
                    proxima_camera = agora + random.uniform(1.5, 4)
                elif not soltar_em and agora >= proxima_camera:
                    formato = random.choice(["direcao", "joystick", "posicao"]) if args.camera == "misto" else args.camera
                    if formato == "direcao" and random.random() < 0.15:
                        conteudo = "botao"  # botão do joystick: câmera volta para o centro
                        proxima_camera = agora + random.uniform(1.5, 4)
                    elif formato == "direcao":
                        conteudo = random.choice(DIRECOES)
                        soltar_em = agora + random.uniform(0.6, 2.0)  # tempo segurando a alavanca
                    elif formato == "joystick":
                        conteudo = json.dumps({"x": round(random.uniform(-1, 1), 2), "y": round(random.uniform(-1, 1), 2)})
                        soltar_em = agora + random.uniform(0.6, 2.0)
                    else:
                        conteudo = json.dumps({"pan": random.randint(-80, 80), "tilt": random.randint(-35, 35)})
                        proxima_camera = agora + random.uniform(1.5, 4)
                    formato_segurado = formato
                    publicar(cliente, "camera/movimento", conteudo)
                    print(f"camera/movimento  {conteudo}")

            if args.com_erros and agora >= proximo_erro:
                topico, conteudo = random.choice(ERROS)
                publicar(cliente, topico, conteudo)
                print(f"(fora do padrão) {topico}  {conteudo}")
                proximo_erro = agora + random.uniform(6, 12)

            time.sleep(0.1)
    except KeyboardInterrupt:
        print("\nSimulador encerrado.")
    finally:
        cliente.loop_stop()
        cliente.disconnect()


def publicar_leituras(cliente, args, temperaturas, inicio, agora):
    """Uma leitura de cada cômodo simulado."""
    for comodo in args.comodos:
        t_base, u_base, l_base = BASES[comodo]
        # temperatura: passeio aleatório que volta devagar para a base
        temperaturas[comodo] += random.uniform(-0.15, 0.15) + (t_base - temperaturas[comodo]) * 0.05
        umidade = u_base + 4 * math.sin((agora - inicio) / 40) + random.uniform(-1, 1)
        luz = max(0, l_base + l_base * 0.25 * math.sin((agora - inicio) / 25) + random.uniform(-15, 15))
        tremor = 0.3 if random.random() < 0.015 else 0.02  # de vez em quando alguém esbarra no ESP32
        acel = {"x": round(random.gauss(0, tremor), 3),
                "y": round(random.gauss(0, tremor), 3),
                "z": round(1 + random.gauss(0, tremor), 3)}

        publicar(cliente, f"casa/{comodo}/sensor/temperatura", f"{temperaturas[comodo]:.1f}")
        publicar(cliente, f"casa/{comodo}/sensor/umidade", f"{umidade:.1f}")
        publicar(cliente, f"casa/{comodo}/sensor/luminosidade", f"{luz:.0f}")
        publicar(cliente, f"casa/{comodo}/sensor/acelerometro", json.dumps(acel))
        if random.random() < 0.005:  # de vez em quando alguém aperta o botão
            publicar(cliente, f"casa/{comodo}/sensor/botao", "1")


if __name__ == "__main__":
    main()
