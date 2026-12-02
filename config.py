"""
Configurações do dashboard e do simulador.

Qualquer valor pode ser trocado por variável de ambiente, sem mexer no código.
Exemplo (porta com TLS):  MQTT_PORTA=8883 MQTT_TLS=1 python app.py
"""
import os
import secrets

# ---------------------------------------------------------------- Broker MQTT
BROKER_HOST = os.getenv("MQTT_HOST", "broker.hivemq.com")
BROKER_PORTA = int(os.getenv("MQTT_PORTA", "1883"))
USAR_TLS = os.getenv("MQTT_TLS", "0") == "1"      # 1 = conecta com TLS (use a porta 8883)
MQTT_USUARIO = os.getenv("MQTT_USUARIO") or None  # só para broker privado (HiveMQ Cloud)
MQTT_SENHA = os.getenv("MQTT_SENHA") or None

# Prefixo único da turma, que vem antes de "casa/" e "camera/"
PREFIXO = os.getenv("MQTT_PREFIXO", "618ace3a-3707-4de4-818b-e68b0b95fa9e")

# O client ID precisa ser único no broker inteiro (o broker público é do mundo todo).
# O sufixo aleatório evita que duas cópias do dashboard (notebook e Pi) derrubem uma à outra.
CLIENT_ID = os.getenv("MQTT_CLIENT_ID", f"dashboard-{PREFIXO[:8]}-{secrets.token_hex(3)}")

# "coringa":   assina casa/+/sensor/+ e camera/#  (recomendado: mostra desvios de nome)
# "explicito": assina exatamente os tópicos listados no enunciado
MODO_ASSINATURA = os.getenv("MODO_ASSINATURA", "coringa")

# ---------------------------------------------------------------- Casa
# Ordem em que os cômodos aparecem na planta.  nome no tópico -> nome exibido
COMODOS = {
    "sala": "Sala de estar",
    "cozinha": "Cozinha",
    "quarto": "Quarto",
    "escritorio": "Escritório",
    "garagem": "Garagem",
}

# Artigo de cada cômodo, para as frases da atividade recente ("A garagem parou...", "no escritório")
ARTIGOS = {
    "sala": "a",
    "cozinha": "a",
    "quarto": "o",
    "escritorio": "o",
    "garagem": "a",
}

# Outros nomes que algum grupo pode usar para o mesmo cômodo
# (escreva sem acento e em minúsculo; espaços e hífens viram "_")
APELIDOS_COMODOS = {
    "sala_de_estar": "sala",
    "saladeestar": "sala",
    "living": "sala",
    "garage": "garagem",
    "kitchen": "cozinha",
    "bedroom": "quarto",
    "office": "escritorio",
}

SENSORES = ["temperatura", "umidade", "luminosidade", "acelerometro"]

# Sensores que não estão na lista do enunciado, mas que o dashboard mostra se aparecerem
SENSORES_EXTRAS = ["botao"]

APELIDOS_SENSORES = {
    "temp": "temperatura",
    "temperature": "temperatura",
    "umid": "umidade",
    "humidity": "umidade",
    "luz": "luminosidade",
    "lux": "luminosidade",
    "ldr": "luminosidade",
    "light": "luminosidade",
    "acel": "acelerometro",
    "accel": "acelerometro",
    "acelerometro_mpu": "acelerometro",
    "accelerometer": "acelerometro",
    "button": "botao",
    "botao_push": "botao",
    "push": "botao",
}

# Unidades exibidas. Confirme com os grupos a unidade da luminosidade e preencha
# (por exemplo "lx" se for lux, "%" se for porcentagem; vazio mostra só o número)
UNIDADES = {
    "temperatura": "°C",
    "umidade": "%",
    "luminosidade": "",
}

# A partir desta temperatura o valor aparece em laranja no cartão do cômodo
TEMPERATURA_ALTA = float(os.getenv("TEMPERATURA_ALTA", "26"))

# Sem mensagem nova por este tempo, o cômodo aparece como "sem sinal"
SEGUNDOS_PARA_OFFLINE = int(os.getenv("SEGUNDOS_PARA_OFFLINE", "15"))

# Quantos segundos de histórico o gráfico de cada cômodo mostra
JANELA_GRAFICO = 300

# Quantas mensagens fora do padrão e quantos eventos de atividade ficam guardados
MAX_FORA_DO_PADRAO = 30
MAX_ATIVIDADE = 40

# Acelerômetro: variação (em g) acima da qual o cômodo registra "movimento detectado".
# Se os grupos mandarem em m/s², o dashboard percebe sozinho e multiplica por 9,81.
LIMIAR_MOVIMENTO_G = 0.2

# ---------------------------------------------------------------- Câmera (simulação)
PAN_LIMITE = 90        # horizontal: graus para cada lado
TILT_LIMITE = 45       # vertical: graus para cima e para baixo
# O joystick manda "cima" quando a alavanca é empurrada e "centro" quando é solta.
# Enquanto estiver empurrada, a câmera anda nesta velocidade.
VELOCIDADE_CAMERA = float(os.getenv("VELOCIDADE_CAMERA", "30"))  # graus por segundo
ZONA_MORTA = 0.12      # joystick: movimentos menores que isso (de -1 a 1) são ignorados
INVERTER_Y = os.getenv("INVERTER_Y", "0") == "1"  # use 1 se "cima" no joystick mover a câmera para baixo

# ---------------------------------------------------------------- Servidor web
PORTA_WEB = int(os.getenv("PORTA_WEB", "5000"))
