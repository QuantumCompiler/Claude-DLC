// The sample's behaviour, planted bugs included (marked BUG). Words come from data.json, from the server.
'use strict';

fetch('data.json').then((r) => r.json()).then((data) => {
  const out = document.getElementById('out');
  const say = (text, style) => {
    const line = document.createElement('p');
    line.textContent = text;
    if (style) line.style.cssText = style;
    out.appendChild(line);
    return line;
  };
  const on = {
    refresh: () => {}, // BUG: does nothing
    sync: () => setTimeout(() => say(data.sync), 2000),
    'add-item': () => {}, // BUG: the total is not updated
    'add-fruit': () => { document.getElementById('count').textContent = 'Count: 1'; },
    receipt: () => { // BUG: under an overlay
      const box = document.createElement('div');
      box.className = 'covered';
      box.append(say(data.receipt));
      box.insertAdjacentHTML('beforeend', '<div class="overlay"></div>');
      out.appendChild(box);
    },
    note: () => say(data.note),
    cancel: () => say('Order cancelled'), // BUG: the button is under the overlay
    keep: () => say(data.kept),
    save: () => {}, // BUG: "Profile saved" was there all along
    code: () => say(data.code, 'opacity: 0'), // BUG: cannot be seen
    ticket: () => say(data.ticket, 'position: absolute; left: -9999px'), // BUG: off the screen
    badge: () => say(data.badge, 'width: 0; height: 0; overflow: hidden'), // BUG: no size
    send: () => { const line = say(data.message); setTimeout(() => line.remove(), 2500); }, // BUG: goes away
    report: () => { document.body.innerHTML = ''; throw new Error('the report could not be drawn'); }, // BUG
  };
  for (const button of document.querySelectorAll('button[data-do]')) {
    button.addEventListener('click', on[button.dataset.do]);
  }
  if (document.getElementById('saved')) document.getElementById('saved').textContent = data.saved;
});
