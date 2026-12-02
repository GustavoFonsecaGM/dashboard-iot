"use strict";

/*
 * Página do dashboard.
 * A cada segundo pergunta ao servidor (GET /api/estado) como está a casa
 * e atualiza só o texto que mudou. Todo dado vindo do broker é inserido com
 * textContent (nunca innerHTML), porque o broker é público e qualquer um
 * poderia publicar HTML malicioso.
 */

const INTERVALO_MS = 1000;
const TIPOS_DE_EVENTO = {
  camera: "Câmera",
  comodo: "Cômodo",
  movimento: "Acelerômetro",
  botao: "Botão",
  fora: "Fora do padrão",
};

const $ = (id) => document.getElementById(id);
const ui = { montado: false, cartoes: new Map(), linhas: new Map(), pedido: 0, timer: null };

/* ------------------------------------------------------------ utilidades */

function salvarPreferencia(chave, valor) {
  try { localStorage.setItem(chave, valor); } catch (e) { /* navegador sem armazenamento */ }
}

const nf = (min, max, extra = {}) =>
  new Intl.NumberFormat("pt-BR", { minimumFractionDigits: min, maximumFractionDigits: max, ...extra });
const FORMATO = {
  temperatura: nf(1, 1),
  umidade: nf(0, 0),
  luminosidade: nf(0, 0),
  decimal: nf(1, 1),
  eixo: nf(2, 2, { signDisplay: "exceptZero" }),
  graus: nf(0, 0, { signDisplay: "exceptZero" }),
  inteiro: nf(0, 0),
};

// Usa o sinal de menos tipográfico (−) em vez do hífen
const menos = (texto) => texto.replace(/-/g, "−");

function formatar(medida, valor) {
  if (valor == null || !Number.isFinite(valor)) return "—";
  if (medida === "luminosidade" && Math.abs(valor) < 10) return FORMATO.decimal.format(valor);
  return menos((FORMATO[medida] || FORMATO.decimal).format(valor));
}

function tempoDesde(segundos) {
  if (segundos < 1.5) return "agora";
  if (segundos < 60) return `há ${Math.round(segundos)} s`;
  if (segundos < 3600) return `há ${Math.floor(segundos / 60)} min`;
  return `há ${Math.floor(segundos / 3600)} h`;
}

function texto(el, valor) {
  if (el.textContent !== valor) el.textContent = valor;
}

function comUnidade(medida, valor, dados) {
  const unidade = (dados.config.unidades || {})[medida] || "";
  const numero = formatar(medida, valor);
  return unidade && numero !== "—" ? `${numero} ${unidade}` : numero;
}

/* ------------------------------------------------------------ tema */

function aplicarRotuloDoTema() {
  const escuro = document.documentElement.dataset.tema !== "claro";
  texto($("rotulo-tema"), escuro ? "Tema claro" : "Tema escuro");
}
$("alternar-tema").addEventListener("click", () => {
  const novo = document.documentElement.dataset.tema === "claro" ? "escuro" : "claro";
  document.documentElement.dataset.tema = novo;
  salvarPreferencia("tema", novo);
  aplicarRotuloDoTema();
});
aplicarRotuloDoTema();

/* ------------------------------------------------------------ montagem */

function montar(dados) {
  const modeloCartao = $("modelo-cartao").content.firstElementChild;
  const modeloLinha = $("modelo-linha").content.firstElementChild;
  for (const c of dados.comodos) {
    const cartao = modeloCartao.cloneNode(true);
    texto(cartao.querySelector(".cartao-nome"), c.nome);
    $("cartoes").appendChild(cartao);
    ui.cartoes.set(c.slug, {
      el: cartao,
      status: cartao.querySelector(".cartao-status"),
      valor: cartao.querySelector(".cartao-valor"),
      umidade: cartao.querySelector(".chip-umidade"),
      luz: cartao.querySelector(".chip-luz"),
      grafico: cartao.querySelector(".cartao-grafico"),
      linha: cartao.querySelector(".grafico-linha"),
      area: cartao.querySelector(".grafico-area"),
    });

    const linha = modeloLinha.cloneNode(true);
    texto(linha.querySelector(".t-nome"), c.nome);
    $("tabela").appendChild(linha);
    ui.linhas.set(c.slug, {
      el: linha,
      umidade: linha.querySelector(".t-umidade"),
      luminosidade: linha.querySelector(".t-luminosidade"),
      x: linha.querySelector(".t-x"),
      y: linha.querySelector(".t-y"),
      z: linha.querySelector(".t-z"),
      ultima: linha.querySelector(".t-ultima"),
    });
  }

  const minutos = Math.round(dados.config.janela / 60);
  texto($("janela"), `Últimos ${minutos} minutos`);
  texto($("info-broker"), dados.config.broker);
  texto($("info-prefixo"), dados.config.prefixo);
  ui.montado = true;
}

/* ------------------------------------------------------------ cômodos */

function situacao(c, dados) {
  if (c.ultimo == null) return { status: "aguardando", texto: "aguardando dados" };
  const segundos = dados.agora - c.ultimo;
  if (segundos <= dados.config.segundos_offline) return { status: "online", texto: tempoDesde(segundos) };
  return { status: "offline", texto: `sem sinal ${tempoDesde(segundos)}` };
}

function botaoApertado(c, dados) {
  const botao = c.sensores.botao;
  if (!botao) return false;
  // Fica "pressionado" por 2 s depois do toque, mesmo que o ESP32 só mande o "1"
  const recente = botao.ultimo_pressionado && dados.agora - botao.ultimo_pressionado < 2;
  return Boolean((botao.valor === true && dados.agora - botao.ts < 2) || recente);
}

function leitura(c, medida, dados) {
  const l = c.sensores[medida];
  if (!l) return "—";
  if (l.valor == null) return l.texto || "—"; // chegou algo que não é número: mostra como veio
  return comUnidade(medida, l.valor, dados);
}

function renderCartao(c, dados) {
  const reg = ui.cartoes.get(c.slug);
  if (!reg) return;
  const st = situacao(c, dados);
  const apertado = botaoApertado(c, dados);
  if (reg.el.dataset.status !== st.status) reg.el.dataset.status = st.status;
  reg.el.classList.toggle("botao-apertado", apertado);
  texto(reg.status, apertado ? "botão pressionado" : st.texto);

  const temp = c.sensores.temperatura;
  const numero = temp && temp.valor != null;
  texto(reg.valor, !temp ? "—" : numero ? `${formatar("temperatura", temp.valor)} °C` : (temp.texto || "—"));
  reg.valor.classList.toggle("cru", Boolean(temp && !numero));
  reg.valor.classList.toggle("antigo", Boolean(temp && temp.retida));
  reg.valor.title = temp && temp.retida ? "Valor guardado no broker (retain). Pode estar desatualizado." : "";
  reg.el.dataset.calor = numero && temp.valor >= dados.config.temperatura_alta ? "quente" : "normal";

  texto(reg.umidade, leitura(c, "umidade", dados));
  texto(reg.luz, leitura(c, "luminosidade", dados));
  desenharGrafico(reg, c.historico, dados);
}

function desenharGrafico(reg, pontos, dados) {
  if (pontos.length < 2) {
    reg.linha.setAttribute("d", "");
    reg.area.setAttribute("d", "");
    return;
  }
  // Enquanto o histórico ainda é curto, mostra só o período que já existe
  const inicio = Math.max(dados.agora - dados.config.janela, pontos[0][0]);
  const janela = Math.max(dados.agora - inicio, 10);
  let min = Infinity;
  let max = -Infinity;
  for (const [, v] of pontos) { min = Math.min(min, v); max = Math.max(max, v); }
  const folga = (max - min) * 0.3 || 0.5;
  const baixo = min - folga;
  const alto = max + folga;
  const X = (t) => (((t - (dados.agora - janela)) / janela) * 100).toFixed(1);
  const Y = (v) => (30 - ((v - baixo) / (alto - baixo)) * 30).toFixed(1);
  let d = "";
  pontos.forEach(([t, v], i) => { d += `${i ? "L" : "M"}${X(t)} ${Y(v)}`; });
  const xFim = X(pontos[pontos.length - 1][0]);
  reg.linha.setAttribute("d", d);
  reg.area.setAttribute("d", `${d}L${xFim} 30L${X(pontos[0][0])} 30Z`);
}

function renderLinha(c, dados) {
  const reg = ui.linhas.get(c.slug);
  if (!reg) return;
  const st = situacao(c, dados);
  if (reg.el.dataset.status !== st.status) reg.el.dataset.status = st.status;
  texto(reg.umidade, leitura(c, "umidade", dados));
  texto(reg.luminosidade, leitura(c, "luminosidade", dados));

  const acel = c.sensores.acelerometro;
  const eixos = acel && acel.valor && typeof acel.valor === "object" ? acel.valor : null;
  for (const e of ["x", "y", "z"]) {
    const v = eixos ? eixos[e] : null;
    texto(reg[e], Number.isFinite(v) ? menos(FORMATO.eixo.format(v)) : "—");
  }
  // Acelerômetro num formato que não deu para separar em x, y e z: mostra como veio
  if (acel && !eixos && acel.texto) texto(reg.x, acel.texto);
  texto(reg.ultima, c.ultimo == null ? "—" : tempoDesde(dados.agora - c.ultimo));
}

/* ------------------------------------------------------------ câmera */

function direcao(valor, positivo, negativo) {
  if (valor > 0.5) return positivo;
  if (valor < -0.5) return negativo;
  return "no centro";
}

function renderCamera(cam, dados) {
  const cfg = dados.config;
  const largura = 33; // tamanho do enquadramento, em % do campo de visão
  const altura = 38;
  const centroX = 50 + (cam.pan / cfg.pan_limite) * 50;
  const centroY = 50 - (cam.tilt / cfg.tilt_limite) * 50;
  const quadro = $("enquadramento").style;
  quadro.left = `${(centroX - largura / 2).toFixed(2)}%`;
  quadro.top = `${(centroY - altura / 2).toFixed(2)}%`;

  texto($("cam-h"), `${menos(FORMATO.graus.format(Math.round(cam.pan)))}°`);
  texto($("cam-h-nota"), direcao(cam.pan, "à direita", "à esquerda"));
  texto($("cam-v"), `${menos(FORMATO.graus.format(Math.round(cam.tilt)))}°`);
  texto($("cam-v-nota"), direcao(cam.tilt, "para cima", "para baixo"));

  // Enquanto o joystick está empurrado a câmera anda; o topo do painel mostra para onde
  const sentidos = [];
  if (cam.vy > 0.1) sentidos.push("para cima");
  if (cam.vy < -0.1) sentidos.push("para baixo");
  if (cam.vx > 0.1) sentidos.push("para a direita");
  if (cam.vx < -0.1) sentidos.push("para a esquerda");
  const ultimo = cam.historico[0];
  const nota = $("cam-ultimo");
  nota.classList.toggle("movendo", sentidos.length > 0);
  if (sentidos.length) texto(nota, `Movendo ${sentidos.join(" e ")}`);
  else texto(nota, ultimo
    ? `Último comando: ${ultimo.descricao.toLowerCase()}, ${tempoDesde(dados.agora - ultimo.ts)}`
    : "Nenhum comando recebido");
}

/* ------------------------------------------------------------ atividade recente */

function renderAtividade(eventos, dados) {
  $("atividade-vazia").hidden = eventos.length > 0;
  $("eventos").replaceChildren(...eventos.slice(0, 12).map((ev) => {
    const li = document.createElement("li");
    li.className = "evento";
    li.dataset.tipo = ev.tipo;

    const ponto = document.createElement("span");
    ponto.className = "evento-ponto";
    ponto.setAttribute("aria-hidden", "true");

    const corpo = document.createElement("div");
    corpo.className = "evento-corpo";
    const frase = document.createElement("p");
    frase.className = "evento-texto";
    frase.textContent = ev.texto;
    if (ev.vezes > 1) {
      const vezes = document.createElement("span");
      vezes.className = "evento-vezes";
      vezes.textContent = ` (${FORMATO.inteiro.format(ev.vezes)} vezes)`;
      frase.append(vezes);
    }
    corpo.append(frase);
    if (ev.detalhe) {
      const detalhe = document.createElement("code");
      detalhe.className = "evento-detalhe";
      detalhe.textContent = ev.detalhe;
      corpo.append(detalhe);
    }
    const meta = document.createElement("p");
    meta.className = "evento-meta";
    const tipo = document.createElement("span");
    tipo.className = "evento-tipo";
    tipo.textContent = TIPOS_DE_EVENTO[ev.tipo] || ev.tipo;
    meta.append(tipo, tempoDesde(dados.agora - ev.ts));
    corpo.append(meta);

    li.append(ponto, corpo);
    return li;
  }));
}

/* ------------------------------------------------------------ ciclo de atualização */

function render(dados) {
  if (!ui.montado) montar(dados);

  const conexao = dados.conexao;
  const estado = conexao.conectado ? "conectado" : conexao.ja_conectou ? "desconectado" : "conectando";
  const pilula = $("conexao");
  if (pilula.dataset.estado !== estado) pilula.dataset.estado = estado;
  const host = dados.config.broker.split(":")[0];
  texto($("conexao-texto"), conexao.conectado ? host : conexao.mensagem);
  pilula.title = conexao.mensagem;
  texto($("total-mensagens"), FORMATO.inteiro.format(dados.total_mensagens));

  for (const c of dados.comodos) {
    renderCartao(c, dados);
    renderLinha(c, dados);
  }
  renderCamera(dados.camera, dados);
  renderAtividade(dados.atividade, dados);
}

async function atualizar() {
  clearTimeout(ui.timer);
  const meuPedido = ++ui.pedido;
  try {
    const resposta = await fetch("/api/estado?metrica=temperatura", { cache: "no-store" });
    if (!resposta.ok) throw new Error(`HTTP ${resposta.status}`);
    const dados = await resposta.json();
    if (meuPedido !== ui.pedido) return;
    $("aviso-servidor").hidden = true;
    render(dados);
  } catch (erro) {
    if (meuPedido !== ui.pedido) return;
    $("aviso-servidor").hidden = false;
  }
  ui.timer = setTimeout(atualizar, INTERVALO_MS);
}

atualizar();
