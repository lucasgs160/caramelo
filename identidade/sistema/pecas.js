// Caramelo: o pouco que precisa de JavaScript. Sem ele, os botões não aparecem e o conteúdo continua inteiro.
const [feito, manual] = { en: ["Copied", "Select and copy"], es: ["Copiado", "Selecciona y copia"], fr: ["Copié", "Sélectionnez et copiez"] }[document.documentElement.lang] || ["Copiado", "Selecione e copie"];
for (const b of document.querySelectorAll("[data-copiar], [data-enviar]")) {
  const texto = b.querySelector("[data-rotulo]") || b, antes = texto.textContent;
  const dizer = t => { texto.textContent = t; setTimeout(() => { texto.textContent = antes; }, 2500); };
  const copiar = async t => { try { await navigator.clipboard.writeText(t); dizer(feito); } catch { dizer(manual); } };
  b.hidden = false;
  b.addEventListener("click", async () => {
    if ("copiar" in b.dataset) return copiar(document.getElementById(b.dataset.copiar).textContent.trim());
    if (!navigator.share) return copiar(b.dataset.enviar);
    try { await navigator.share({ title: "Caramelo", url: b.dataset.enviar }); } catch { /* a pessoa desistiu */ }
  });
}
