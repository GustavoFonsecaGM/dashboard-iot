```
sudo apt install -y git python3-venv     # garante que o git e o venv estão instalados
git clone https://github.com/gustavofonsecagm/dashboard-iot.git
cd dashboard-iot
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
hostname -I                               # anota o IP antes de ligar o dashboard
python app.py                             # tem que aparecer "Conectado a broker.hivemq.com:1883"
``` 
