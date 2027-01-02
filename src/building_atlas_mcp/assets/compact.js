(() => {
  const bar = document.querySelector('.workspace .topbar');
  // Saved HTML serializes the existing control but not its event handler.
  bar.querySelectorAll('#compact-toggle').forEach(node => node.remove());
  const button = document.createElement('button');
  button.id = 'compact-toggle';
  button.className = 'btn';
  button.type = 'button';
  function show(expanded) {
    document.body.classList.toggle('atlas-expanded', expanded);
    button.setAttribute('aria-expanded', String(expanded));
    button.textContent = expanded ? '핵심만 보기' : '상세 화면 보기';
  }
  show(false);
  button.onclick = () => show(button.getAttribute('aria-expanded') !== 'true');
  bar.append(button);
})();
