// STATE
let currentChatId = null;
let currentMessages = [];
let currentProvider = 'groq';
let currentModel = 'llama-3.3-70b-versatile';
let currentLang = 'ta';
let currentUser = null;
let allSubsidies = [];
let renameTargetId = null;
let deleteTargetId = null;   // for delete confirm
let nameMode = null;         // 'new' | 'rename' | 'delete' | null

const LANGS = [
  { code:'ta', flag:'🇮🇳', name:'தமிழ்', en:'Tamil',
    prompt:'You MUST reply ONLY in Tamil (தமிழ்) language. Even if the user writes in English or Hindi, reply only in Tamil.' },
  { code:'en', flag:'🇬🇧', name:'English', en:'English',
    prompt:'You MUST reply ONLY in English. Even if the user writes in Tamil or Hindi, reply only in English.' },
  { code:'hi', flag:'🇮🇳', name:'हिंदी', en:'Hindi',
    prompt:'You MUST reply ONLY in Hindi (हिंदी) language.' },
  { code:'te', flag:'🇮🇳', name:'తెలుగు', en:'Telugu',
    prompt:'You MUST reply ONLY in Telugu (తెలుగు) language.' },
  { code:'kn', flag:'🇮🇳', name:'ಕನ್ನಡ', en:'Kannada',
    prompt:'You MUST reply ONLY in Kannada (ಕನ್ನಡ) language.' },
  { code:'ml', flag:'🇮🇳', name:'മലയാളം', en:'Malayalam',
    prompt:'You MUST reply ONLY in Malayalam (മലയാളം) language.' },
];

document.addEventListener('DOMContentLoaded', () => {
  loadUser();
  buildLangList();
  checkOllamaStatus();
  loadChatList();
  setupEventListeners();
  updateBarInfo();
});

// AUTH
function loadUser() {
  try {
    const raw = sessionStorage.getItem('farmUser') || sessionStorage.getItem('farmer_user');
    if (raw) {
      currentUser = JSON.parse(raw);
      sessionStorage.setItem('farmUser', raw);
    }
  } catch(e) {}
  renderAuthArea();
}

function renderAuthArea() {
  const area = document.getElementById('auth-area');
  if (!area) return;

  if (currentUser) {
    const first = (currentUser.name && currentUser.name.trim()[0]) || 'U';
    area.innerHTML = `
      <div style="position:relative;">
        <button class="avatar-btn" id="avatar-btn" title="${currentUser.name}">
          <span class="avatar-letter">${first}</span>
        </button>
        <div class="profile-drop" id="profile-drop">
          <div class="pd-top">
            <div class="pd-circle">${first}</div>
            <div class="pd-info">
              <div class="pd-name">${currentUser.name || ''}</div>
              <div class="pd-email">${currentUser.email || ''}</div>
              <div class="pd-phone">📞 ${currentUser.phone || ''}</div>
            </div>
          </div>
          <div class="pd-line"></div>
          <button class="pd-logout" id="pd-logout">
            <i class="fa fa-right-from-bracket"></i> வெளியேறு
          </button>
        </div>
      </div>`;
    document.getElementById('avatar-btn').addEventListener('click', e => {
      e.stopPropagation();
      document.getElementById('profile-drop').classList.toggle('open');
    });
    document.getElementById('pd-logout').addEventListener('click', () => {
      sessionStorage.removeItem('farmUser');
      sessionStorage.removeItem('farmer_user');
      currentUser = null; renderAuthArea(); loadChatList();
    });
  } else {
    area.innerHTML = `
      <a href="/login" class="signin-btn-link">
        <button class="signin-btn" type="button">
          <i class="fa fa-right-to-bracket"></i>
          கணக்கில் உள்நுழை
        </button>
      </a>`;
  }
}

// LANGUAGE
function buildLangList() {
  const list = document.getElementById('lang-list');
  if (!list) return;
  list.innerHTML = LANGS.map(l => `
    <div class="lopt ${l.code===currentLang?'active':''}" data-code="${l.code}">
      <span class="lopt-flag">${l.flag}</span>
      <div><div class="lopt-name">${l.name}</div><div class="lopt-en">${l.en}</div></div>
      <i class="fa fa-check lopt-chk"></i>
    </div>`).join('');
  list.querySelectorAll('.lopt').forEach(el => {
    el.addEventListener('click', () => {
      currentLang = el.dataset.code;
      const lang = LANGS.find(x => x.code === currentLang);
      document.getElementById('lang-flag').textContent = lang.flag;
      document.getElementById('lang-label').textContent = lang.name;
      list.querySelectorAll('.lopt').forEach(x => x.classList.remove('active'));
      el.classList.add('active');
      closeLangDrop();
      updateBarInfo();
    });
  });
}

function getLangPrompt() {
  return (LANGS.find(l => l.code === currentLang) || LANGS[0]).prompt;
}

function updateBarInfo() {
  const lang = LANGS.find(l => l.code === currentLang) || LANGS[0];
  const barLang = document.getElementById('bar-lang');
  const barModel = document.getElementById('bar-model');
  const modelBadge = document.getElementById('model-badge');
  if (barLang) barLang.textContent = `AI ${lang.name}-ல் பதிலளிக்கும்`;
  const mLabel = `${currentProvider === 'groq' ? 'Groq' : 'Ollama'} / ${currentModel}`;
  if (barModel) barModel.textContent = mLabel;
  if (modelBadge) modelBadge.textContent = mLabel;
  const btnLabel = document.getElementById('model-btn-label');
  if (btnLabel) {
    const shortModel = currentModel.length > 20 ? currentModel.substring(0,20)+'…' : currentModel;
    btnLabel.textContent = `${currentProvider === 'groq' ? 'Groq' : 'Ollama'} • ${shortModel}`;
  }
}

// OLLAMA
async function checkOllamaStatus() {
  try {
    const res = await fetch('/api/ollama/status');
    const data = await res.json();
    const badge = document.getElementById('ollama-status');
    if (badge) {
      badge.textContent = data.running ? '✅ இயங்குகிறது' : '❌ இயங்கவில்லை';
      badge.className = 'ollama-status ' + (data.running ? 'running' : 'offline');
    }
    if (data.running) loadOllamaModels();
    else showOllamaOffline();
  } catch(e) { showOllamaOffline(); }
}

async function loadOllamaModels() {
  const list = document.getElementById('ollama-models-list');
  if (!list) return;
  try {
    const res = await fetch('/api/ollama/models');
    const data = await res.json();
    if (data.models && data.models.length > 0) {
      list.innerHTML = data.models.map(m => `
        <div class="model-opt" data-provider="ollama" data-model="${m}">
          <div class="mo-left"><div class="mo-name">${m}</div><div class="mo-desc">Local Ollama</div></div>
          <i class="fa fa-check mo-chk"></i>
        </div>`).join('');
      list.querySelectorAll('.model-opt').forEach(el => {
        el.addEventListener('click', () => selectModel(el));
      });
    } else {
      list.innerHTML = `<div class="mo-offline">மாடல் இல்லை</div>
        <div class="mo-install">terminal-ல் <code>ollama pull llama3</code> இயக்கவும்</div>`;
    }
  } catch(e) { showOllamaOffline(); }
}

function showOllamaOffline() {
  const list = document.getElementById('ollama-models-list');
  if (list) list.innerHTML = `<div class="mo-offline">Ollama இயங்கவில்லை</div>
    <div class="mo-install">நிறுவ: <a href="https://ollama.ai" target="_blank" rel="noopener noreferrer">ollama.ai</a> → <code>ollama serve</code></div>`;
}

// MODEL
function selectModel(el) {
  document.querySelectorAll('.model-opt').forEach(x => x.classList.remove('active'));
  el.classList.add('active');
  currentProvider = el.dataset.provider;
  currentModel = el.dataset.model;
  closeModelDrop();
  updateBarInfo();
}

function closeModelDrop() {
  document.getElementById('model-drop')?.classList.remove('open');
  document.getElementById('model-arrow')?.classList.remove('open');
}
function closeLangDrop() {
  document.getElementById('lang-drop')?.classList.remove('open');
  document.getElementById('lang-arrow')?.classList.remove('open');
}

/* ========= COMMON NAME / DELETE MODAL (rn-modal) ========= */

function openNameModal(mode, chatId, currentTitle) {
  // mode: 'new' | 'rename'
  nameMode = mode;
  deleteTargetId = null;
  renameTargetId = chatId || null;

  const titleEl   = document.querySelector('#rn-modal .modal-head h2');
  const input     = document.getElementById('rn-input');
  const inputWrap = input.parentElement;
  const saveBtn   = document.getElementById('rn-save');
  const cancelBtn = document.getElementById('rn-cancel');
  const sub       = document.getElementById('rn-sub-text');

  if (sub) sub.textContent = '';
  if (inputWrap) inputWrap.style.display = 'block';

  if (mode === 'new') {
    if (titleEl) titleEl.innerHTML = '<i class="fa fa-plus"></i> புதிய உரையாடல்';
    input.value = currentTitle || '';
    input.placeholder = 'புதிய உரையாடல் பெயர்';
    if (saveBtn) saveBtn.textContent = 'தொடங்கு';
  } else {
    if (titleEl) titleEl.innerHTML = '<i class="fa fa-pen"></i> பெயர் மாற்றவும்';
    input.value = currentTitle || '';
    input.placeholder = 'புதிய பெயர்';
    if (saveBtn) saveBtn.textContent = 'சேமி';
  }
  if (cancelBtn) cancelBtn.textContent = 'ரத்து';

  document.getElementById('rn-modal').style.display = 'flex';
  setTimeout(() => input.focus(), 100);
}

function openDeleteConfirm(chatId, title) {
  // same popup style as new chat, but without textbox
  nameMode = 'delete';
  deleteTargetId = chatId;
  renameTargetId = null;

  const modal     = document.getElementById('rn-modal');
  const titleEl   = document.querySelector('#rn-modal .modal-head h2');
  const input     = document.getElementById('rn-input');
  const inputWrap = input.parentElement;
  const saveBtn   = document.getElementById('rn-save');
  const cancelBtn = document.getElementById('rn-cancel');
  const sub       = document.getElementById('rn-sub-text');

  if (titleEl) titleEl.innerHTML = '<i class="fa fa-trash"></i> உரையாடலை நீக்கவா?';

  if (inputWrap) inputWrap.style.display = 'none';
  input.value = '';

  if (saveBtn) saveBtn.textContent = 'நீக்கு';
  if (cancelBtn) cancelBtn.textContent = 'ரத்து';

  if (sub) {
    sub.textContent = `“${title || 'உரையாடல்'}” உரையாடலை நிச்சயமாக நீக்கவா?`;
  }

  modal.style.display = 'flex';
}

function resetRenameModalLayout() {
  const input     = document.getElementById('rn-input');
  const inputWrap = input.parentElement;
  const saveBtn   = document.getElementById('rn-save');
  const cancelBtn = document.getElementById('rn-cancel');
  const sub       = document.getElementById('rn-sub-text');

  if (inputWrap) inputWrap.style.display = 'block';
  input.value = '';
  if (sub) sub.textContent = '';

  if (nameMode === 'new') {
    if (saveBtn) saveBtn.textContent = 'தொடங்கு';
  } else if (nameMode === 'rename') {
    if (saveBtn) saveBtn.textContent = 'சேமி';
  } else {
    if (saveBtn) saveBtn.textContent = 'சேமி';
  }
  if (cancelBtn) cancelBtn.textContent = 'ரத்து';
}

// CHAT
function newChat() {
  openNameModal('new', null, '');
}

function useChip(btn) {
  const txt = btn.textContent.replace(/^[\p{Emoji}\s]+/u,'').trim();
  document.getElementById('chat-input').value = txt;
  sendMessage();
}

async function sendMessage() {
  const input = document.getElementById('chat-input');
  const msg = input.value.trim();
  if (!msg) return;
  input.value = '';

  document.getElementById('welcome-screen').style.display = 'none';
  const hist = document.getElementById('chat-messages');
  hist.style.display = 'flex';

  appendMessage('user', msg);
  currentMessages.push({ role:'user', content:msg, ts: Date.now() });

  if (!currentChatId) {
    await new Promise(resolve => {
      openNameModal('new', null, '');
      const btn = document.getElementById('rn-save');
      const handler = () => {
        btn.removeEventListener('click', handler);
        resolve();
      };
      btn.addEventListener('click', handler);
    });
  }

  const botId = 'bot-' + Date.now();
  const botEl = document.createElement('div');
  botEl.className = 'msg msg-bot';
  botEl.id = botId;
  botEl.innerHTML = `
    <div class="msg-content" id="${botId}-content">⏳ சிந்திக்கிறது...</div>
    <div class="msg-time">${new Date().toLocaleTimeString('ta-IN',{hour:'2-digit',minute:'2-digit'})}</div>`;
  hist.appendChild(botEl);
  hist.scrollTop = hist.scrollHeight;

  document.getElementById('send-btn').disabled = true;

  try {
    const res = await fetch('/api/chat', {
      method:'POST',
      headers:{'Content-Type':'application/json'},
      body: JSON.stringify({
        message: msg,
        lang_prompt: getLangPrompt(),
        provider: currentProvider,
        model: currentModel
      })
    });
    const contentEl = document.getElementById(`${botId}-content`);
    contentEl.textContent = '';
    const reader = res.body.getReader();
    const decoder = new TextDecoder();
    let botText = '';
    while (true) {
      const { done, value } = await reader.read();
      if (done) break;
      const chunk = decoder.decode(value);
      const lines = chunk.split('\n');
      for (const line of lines) {
        if (line.startsWith('data: ')) {
          try {
            const d = JSON.parse(line.slice(6));
            if (d.answer) {
              botText += d.answer;
              contentEl.textContent = botText;
              hist.scrollTop = hist.scrollHeight;
            }
          } catch(e) {}
        }
      }
    }
    currentMessages.push({ role:'bot', content:botText, ts: Date.now() });
    await saveChat(document.getElementById('chat-title').textContent);
    loadChatList();
  } catch(e) {
    const contentEl = document.getElementById(`${botId}-content`);
    if (contentEl) contentEl.textContent = '❌ பிழை ஏற்பட்டது. மீண்டும் முயற்சிக்கவும்.';
  }
  document.getElementById('send-btn').disabled = false;
}

function appendMessage(role, text) {
  const hist = document.getElementById('chat-messages');
  const el = document.createElement('div');
  el.className = `msg msg-${role}`;
  el.innerHTML = `<div class="msg-content">${escapeHtml(text)}</div>
    <div class="msg-time">${new Date().toLocaleTimeString('ta-IN',{hour:'2-digit',minute:'2-digit'})}</div>`;
  hist.appendChild(el);
  hist.scrollTop = hist.scrollHeight;
}

function escapeHtml(t) {
  return String(t)
    .replace(/&/g,'&amp;')
    .replace(/</g,'&lt;')
    .replace(/>/g,'&gt;')
    .replace(/\n/g,'<br>');
}

// SAVE / LOAD CHATS
async function saveChat(title) {
  const userId = currentUser ? currentUser.id : 'guest';
  await fetch('/api/chats/save', {
    method:'POST',
    headers:{'Content-Type':'application/json'},
    body: JSON.stringify({
      chat_id: currentChatId, title,
      messages: currentMessages,
      created_at: Date.now(), user_id: userId
    })
  });
}

async function loadChatList() {
  const userId = currentUser ? currentUser.id : 'guest';
  const list = document.getElementById('chat-list');
  try {
    const res = await fetch(`/api/chats?user_id=${userId}`);
    const chats = await res.json();
    if (!chats.length) {
      list.innerHTML = '<div class="no-chats">இன்னும் உரையாடல்கள் இல்லை</div>';
      return;
    }
    list.innerHTML = chats.map(c => {
      const d = new Date(c.createdAt);
      const timeStr = d.toLocaleTimeString('ta-IN',{hour:'2-digit',minute:'2-digit'});
      const safeTitle = escapeHtml(c.title||'உரையாடல்');
      return `
        <div class="chat-item ${c.id===currentChatId?'active':''}" data-id="${c.id}">
          <div class="ci-left" onclick="loadChat('${c.id}')">
            <div class="ci-av">💬</div>
            <div class="ci-txt">
              <div class="ci-title" id="ci-title-${c.id}">${safeTitle}</div>
              <div class="ci-sub">${d.toLocaleDateString('ta-IN')}</div>
            </div>
          </div>
          <div class="ci-right">
            <span class="ci-time">${timeStr}</span>
            <div class="ci-acts">
              <button class="eico" title="பெயர் மாற்று" onclick="openRename('${c.id}','${safeTitle}')">
                <i class="fa fa-pen"></i>
              </button>
              <button class="dico" title="நீக்கு" onclick="deleteChat('${c.id}','${safeTitle}')">
                <i class="fa fa-trash"></i>
              </button>
            </div>
          </div>
        </div>`;
    }).join('');
  } catch(e) {
    list.innerHTML = '<div class="no-chats">பிழை ஏற்பட்டது</div>';
  }
}

async function loadChat(chatId) {
  try {
    const res = await fetch(`/api/chats/${chatId}`);
    const chat = await res.json();
    if (chat.error) return;
    currentChatId = chatId;
    currentMessages = chat.messages || [];
    document.getElementById('chat-title').textContent = chat.title || 'உரையாடல்';
    const hist = document.getElementById('chat-messages');
    hist.innerHTML = '';
    hist.style.display = 'flex';
    document.getElementById('welcome-screen').style.display = 'none';
    currentMessages.forEach(m => appendMessage(m.role, m.content));
    loadChatList();
  } catch(e) { alert('உரையாடல் ஏற்றுவதில் பிழை'); }
}

// RENAME / DELETE HANDLING
function openRename(chatId, currentTitle) {
  openNameModal('rename', chatId, currentTitle || '');
}

async function doRename() {
  const input = document.getElementById('rn-input');
  const newTitle = input.value.trim();

  if (nameMode === 'delete' && deleteTargetId) {
    await reallyDelete(deleteTargetId);
    closeRenameModal();
    return;
  }

  if (!newTitle && nameMode !== 'delete') {
    alert('புதிய பெயர் காலியாக இருக்க முடியாது');
    return;
  }

  if (nameMode === 'new') {
    currentChatId = 'chat_' + Date.now();
    currentMessages = [];
    document.getElementById('chat-title').textContent = newTitle;
    document.getElementById('chat-messages').innerHTML = '';
    document.getElementById('chat-messages').style.display = 'flex';
    document.getElementById('welcome-screen').style.display = 'none';
    await saveChat(newTitle);
    await loadChatList();
    closeRenameModal();
    return;
  }

  if (nameMode === 'rename') {
    if (!renameTargetId) return;
    try {
      const res = await fetch(`/api/chats/${renameTargetId}/rename`, {
        method:'PUT',
        headers:{'Content-Type':'application/json'},
        body: JSON.stringify({ title: newTitle })
      });
      const data = await res.json();
      if (data.success) {
        const el = document.getElementById(`ci-title-${renameTargetId}`);
        if (el) el.textContent = newTitle;
        if (renameTargetId === currentChatId) {
          document.getElementById('chat-title').textContent = newTitle;
        }
        closeRenameModal();
        loadChatList();
      } else if (data.error) {
        alert(data.error);
      }
    } catch(e) {
      alert('பெயர் மாற்றுவதில் பிழை');
    }
    return;
  }
}

function closeRenameModal() {
  document.getElementById('rn-modal').style.display = 'none';
  renameTargetId = null;
  deleteTargetId = null;
  nameMode = null;
  resetRenameModalLayout();
}

async function reallyDelete(chatId) {
  try {
    await fetch(`/api/chats/${chatId}`, { method:'DELETE' });
    if (chatId === currentChatId) {
      currentChatId = null;
      currentMessages = [];
      const hist = document.getElementById('chat-messages');
      hist.innerHTML = '';
      hist.style.display = 'none';
      document.getElementById('welcome-screen').style.display = 'flex';
      document.getElementById('chat-title').textContent = 'விவசாய AI உதவியாளர்';
    }
    await loadChatList();
  } catch(e) { alert('நீக்குவதில் பிழை'); }
}

function deleteChat(chatId, title) {
  openDeleteConfirm(chatId, title);
}

// SUBSIDIES
async function loadSubsidies() {
  const list = document.getElementById('sub-list');
  if (!list) return;
  if (allSubsidies.length === 0) {
    list.innerHTML = '<div class="sub-empty">⏳ திட்டங்கள் ஏற்றுகிறது...</div>';
    try {
      const res = await fetch('/api/subsidies');
      allSubsidies = await res.json();
    } catch(e) {
      list.innerHTML = '<div class="sub-empty">❌ திட்டங்கள் ஏற்றுவதில் பிழை</div>';
      return;
    }
  }
  renderSubsidies('all');
}

function renderSubsidies(tab) {
  const list = document.getElementById('sub-list');
  if (!list) return;
  const filtered = tab === 'all' ? allSubsidies : allSubsidies.filter(s => s.category === tab);
  if (!filtered.length) {
    list.innerHTML = '<div class="sub-empty">இந்த வகையில் திட்டங்கள் இல்லை</div>';
    return;
  }
  list.innerHTML = filtered.map(s => `
    <div class="sub-card">
      <div class="sub-badge">${getCatLabel(s.category)}</div>
      <h3>${s.tamil_name} <small style="color:#8b949e;font-size:.78rem;">(${s.name})</small></h3>
      <p>${s.desc}</p>
      <div style="font-size:.79rem;color:#8b949e;margin-bottom:9px;">
        💰 <strong style="color:#22c55e;">${s.amount}</strong> &nbsp;|&nbsp;
        👥 ${s.eligibility}
      </div>
      <a href="${s.link}" target="_blank" rel="noopener noreferrer" class="alink"><i class="fa fa-arrow-up-right-from-square"></i> மேலும் அறிய</a>
    </div>`).join('');
}

function getCatLabel(cat) {
  const m = {central:'மத்திய அரசு',state:'மாநில அரசு',fertilizer:'உர மானியம்',irrigation:'நீர்ப்பாசனம்',loan:'கடன் திட்டம்'};
  return m[cat] || cat;
}

// WEATHER
async function fetchWeather(city, lat, lon) {
  const out = document.getElementById('weather-out');
  if (!out) return;
  out.innerHTML = '<div class="wx-load">⏳ வானிலை தகவல் பெறுகிறது...</div>';
  try {
    let url = '/api/weather?';
    if (lat !== undefined && lon !== undefined) url += `lat=${lat}&lon=${lon}`;
    else url += `city=${encodeURIComponent(city)}`;
    const res = await fetch(url);
    const data = await res.json();
    if (data.error) {
      out.innerHTML = `<div class="wx-err"><i class="fa fa-triangle-exclamation"></i> ${data.error}</div>`;
      return;
    }
    const t = data.today;
    const daysHtml = data.days.map(d => {
      let badge = '';
      if (d.is_today) badge = '<span class="wxc-badge-t">இன்று</span>';
      else if (d.is_past) badge = '<span class="wxc-badge-p">கடந்தது</span>';
      const content = d.temp !== null
        ? `<div class="wxc-icon">${d.icon}</div>
           <div class="wxc-temp">${d.temp}°C</div>
           <div class="wxc-mm">${d.temp_min}° / ${d.temp_max}°</div>
           <div class="wxc-desc">${d.desc}</div>
           <div class="wxc-det"><span>💧${d.humidity}%</span><span>💨${d.wind}km/h</span></div>`
        : `<div class="wxc-icon">❓</div><div class="wxc-nd">தரவு இல்லை</div>`;
      return `<div class="wxc ${d.is_today?'wxc-today':''} ${d.is_past?'wxc-past':''}">
        ${badge}
        <div class="wxc-day">${d.day}</div>
        <div class="wxc-date">${d.date}</div>
        ${content}
      </div>`;
    }).join('');

    const tip = getTip(t);
    out.innerHTML = `
      <div class="wx-head">
        <div class="wx-city">📍 ${data.city}</div>
        <div class="wx-now">
          <div class="wx-now-icon">${t.icon}</div>
          <div>
            <div class="wx-temp">${t.temp}°C</div>
            <div class="wx-desc">${t.desc}</div>
            <div class="wx-feels">உணர்வு வெப்பம்: ${t.feels}°C</div>
          </div>
          <div class="wx-stats">
            <span>💧 ஈரப்பதம்: ${t.humidity}%</span>
            <span>💨 காற்று: ${t.wind} km/h</span>
            <span>🌡️ Min/Max: ${t.temp_min}° / ${t.temp_max}°</span>
          </div>
        </div>
      </div>
      <div class="wx-tl">
        <span>2 நாள் முன்</span><span>நேற்று</span><span style="color:#22c55e;font-weight:600;">இன்று</span>
        <span>நாளை</span><span>நாளைமறுதினம்</span>
      </div>
      <div class="wx-cards">${daysHtml}</div>
      <div class="wx-tips">
        <h4>🌾 விவசாய ஆலோசனை</h4>
        ${tip}
      </div>`;
  } catch(e) {
    out.innerHTML = `<div class="wx-err">❌ வானிலை சேவை இணைக்கவில்லை: ${e.message}</div>`;
  }
}

function getTip(t) {
  const tips = [];
  if (t.humidity > 80) tips.push('<p>🔴 அதிக ஈரப்பதம் — பூஞ்சை நோய்கள் வரலாம். கவனமாக இருங்கள்.</p>');
  if (t.humidity < 40) tips.push('<p>🟡 குறைந்த ஈரப்பதம் — பயிர்களுக்கு கூடுதல் நீர் தேவைப்படலாம்.</p>');
  if (t.temp > 35) tips.push('<p>🌡️ அதிக வெப்பம் — காலையில் நீர்ப்பாசனம் செய்யுங்கள்.</p>');
  if (t.temp < 15) tips.push('<p>❄️ குளிர் வெப்பநிலை — குளிர்கால பயிர்களுக்கு ஏற்றது.</p>');
  if (t.wind > 30) tips.push('<p>💨 அதிக காற்று — தெளிப்பு நீர்ப்பாசனம் தவிர்க்கவும்.</p>');
  if (!tips.length) tips.push('<p>✅ வானிலை விவசாயத்திற்கு சாதகமாக உள்ளது!</p>');
  return tips.join('');
}

// CROP RECOMMEND
async function getCropRecommend() {
  const btn = document.getElementById('crop-submit');
  const res = document.getElementById('crop-result');
  const fields = {
    nitrogen: document.getElementById('cr-n').value,
    phosphorus: document.getElementById('cr-p').value,
    potassium: document.getElementById('cr-k').value,
    temperature: document.getElementById('cr-t').value,
    humidity: document.getElementById('cr-h').value,
    ph: document.getElementById('cr-ph').value,
    rainfall: document.getElementById('cr-r').value
  };
  if (Object.values(fields).some(v => !v)) {
    res.innerHTML = '<div class="crop-err">⚠️ அனைத்து மதிப்புகளையும் உள்ளிடவும்</div>';
    return;
  }
  btn.disabled = true;
  res.innerHTML = '<div class="crop-load">⏳ பரிந்துரை கணக்கிடுகிறது...</div>';
  try {
    const r = await fetch('/api/crop-recommend', {
      method:'POST',
      headers:{'Content-Type':'application/json'},
      body: JSON.stringify(fields)
    });
    const data = await r.json();
    if (data.error) {
      res.innerHTML = `<div class="crop-err">❌ ${data.error}</div>`;
      return;
    }

    const medals = ['🥇','🥈','🥉'];
    const top = data.top3 || [];

    const bestDist = top.length ? (top[0].distance || 0) : 0;
    const worstDist = top.length ? (top[top.length - 1].distance || 0) : 0;
    const distRange = Math.max(0.0001, worstDist - bestDist);

    function percentFor(c) {
      const raw = c.distance || 0;
      let norm = 1 - (raw - bestDist) / distRange;
      norm = Math.min(1, Math.max(0, norm));
      return Math.round(norm * 100);
    }

    const bestPct = top.length ? percentFor(top[0]) : 100;

    res.innerHTML = `
      <div class="crop-best-box">
        <div class="cb-label">சிறந்த பரிந்துரை</div>
        <div class="cb-name">${data.best_crop}</div>
        <div class="cb-en">${data.best_english}</div>
        <div class="cb-meta">
          <span>🗓️ ${data.season || '–'}</span>
          <span>🌍 ${data.soil || '–'}</span>
          <span class="cb-pct">${bestPct}% பொருத்தம்</span>
        </div>
      </div>
      <div class="top3-title">🏆 முதல் 3 பரிந்துரைகள்</div>
      ${top.map((c,i) => {
        const pct = percentFor(c);
        return `
        <div class="rank-card ${i===0?'r1':''}">
          <div class="rl">
            <span class="rmed">${medals[i]||'·'}</span>
            <div>
              <div class="rtn">${c.tamil_name}</div>
              <div class="ren">${c.crop}</div>
            </div>
          </div>
          <div class="rr">
            <span class="rdl">பொருத்தம்</span>
            <span class="rdv">${pct}%</span>
            <span class="rsn">${c.season||''}</span>
          </div>
        </div>`;
      }).join('')}
    `;
  } catch(e) {
    res.innerHTML = '<div class="crop-err">❌ சேவை இணைக்கவில்லை</div>';
  }
  btn.disabled = false;
}
async function runFertilizerOCR() {
  const input = document.getElementById('fert-image-input');
  const result = document.getElementById('fert-ocr-result');
  const btn = document.getElementById('fert-scan-btn');

  if (!input || !input.files || !input.files[0]) {
    result.innerHTML = '<div class="ocr-err">முதலில் ஒரு லேபல் படத்தை தேர்வு செய்யவும்.</div>';
    return;
  }

  const fd = new FormData();
  fd.append('file', input.files[0]);

  btn.disabled = true;
  const oldText = btn.textContent;
  btn.textContent = 'படம் வாசிக்கிறது...';
  result.innerHTML = '<div class="ocr-loading">லேபல் படத்தை வாசித்து தமிழில் மாற்றுகிறது...</div>';

  try {
    const res = await fetch('/api/fertilizer-ocr', {
      method: 'POST',
      body: fd
    });

    const text = await res.text();
    let data = null;
    try {
      data = JSON.parse(text);
    } catch (e) {
      result.innerHTML =
        '<div class="ocr-err">Server non-JSON response:<br>' +
        escapeHtml(text) + '</div>';
      return;
    }

    if (!res.ok || !data.success) {
      result.innerHTML =
        '<div class="ocr-err">பிழை: ' +
        escapeHtml(data.error || 'Unknown error') + '</div>';
      return;
    }

    result.innerHTML = `
      <div class="ocr-card">
        <div class="ocr-row">
          <strong>பொருள் பெயர்:</strong>
          ${escapeHtml(data.product_name || 'கண்டறியப்படவில்லை')}
        </div>
        <div class="ocr-row">
          <strong>லேபல் உரை (English):</strong><br>
          ${nl2br(escapeHtml(data.label_text || '-'))}
        </div>
        <div class="ocr-row">
          <strong>Dosage / Usage (English):</strong><br>
          ${nl2br(escapeHtml(data.dosage_english || '-'))}
        </div>
        <div class="ocr-row">
          <strong>தமிழில் வழிமுறை:</strong><br>
          ${nl2br(escapeHtml(data.dosage_tamil || '-'))}
        </div>
        <div class="ocr-row ocr-warn">
          <strong>எச்சரிக்கை:</strong><br>
          ${nl2br(escapeHtml(data.warning_tamil || '-'))}
        </div>
      </div>
    `;
  } catch (e) {
    result.innerHTML =
      '<div class="ocr-err">Fetch error: ' +
      escapeHtml(String(e)) + '</div>';
  } finally {
    btn.disabled = false;
    btn.textContent = oldText;
  }
}

// EVENTS
function setupEventListeners() {
  document.getElementById('send-btn')?.addEventListener('click', sendMessage);
  document.getElementById('chat-input')?.addEventListener('keydown', e => {
    if (e.key === 'Enter' && !e.shiftKey) { e.preventDefault(); sendMessage(); }
  });

  document.getElementById('new-chat-btn')?.addEventListener('click', newChat);
  document.getElementById('new-chat-icon')?.addEventListener('click', newChat);

  document.getElementById('model-btn')?.addEventListener('click', e => {
    e.stopPropagation();
    const drop = document.getElementById('model-drop');
    const arrow = document.getElementById('model-arrow');
    drop?.classList.toggle('open');
    arrow?.classList.toggle('open');
    closeLangDrop();
  });
  document.querySelectorAll('.model-opt').forEach(el => {
    el.addEventListener('click', () => selectModel(el));
  });

  document.getElementById('lang-btn')?.addEventListener('click', e => {
    e.stopPropagation();
    const drop = document.getElementById('lang-drop');
    const arrow = document.getElementById('lang-arrow');
    drop?.classList.toggle('open');
    arrow?.classList.toggle('open');
    closeModelDrop();
  });

  // subsidies
  document.getElementById('sub-trigger')?.addEventListener('click', e => {
    e.preventDefault();
    const m = document.getElementById('sub-modal');
    m.style.display = 'flex';
    loadSubsidies();
  });
  document.getElementById('sub-close')?.addEventListener('click', () => {
    document.getElementById('sub-modal').style.display = 'none';
  });
  document.getElementById('sub-tabs')?.addEventListener('click', e => {
    const tab = e.target.closest('.tab');
    if (!tab) return;
    document.querySelectorAll('#sub-tabs .tab').forEach(t => t.classList.remove('active'));
    tab.classList.add('active');
    renderSubsidies(tab.dataset.tab);
  });

  // crop recommend
  document.getElementById('crop-recommend-trigger')?.addEventListener('click', e => {
    e.preventDefault();
    document.getElementById('crop-modal').style.display = 'flex';
  });
  document.getElementById('crop-close')?.addEventListener('click', () => {
    document.getElementById('crop-modal').style.display = 'none';
  });
  document.getElementById('crop-submit')?.addEventListener('click', getCropRecommend);

  // weather
  document.getElementById('weather-trigger')?.addEventListener('click', e => {
    e.preventDefault();
    document.getElementById('weather-modal').style.display = 'flex';
  });
  document.getElementById('weather-close')?.addEventListener('click', () => {
    document.getElementById('weather-modal').style.display = 'none';
  });
  document.getElementById('weather-search-btn')?.addEventListener('click', () => {
    const city = document.getElementById('weather-search').value.trim();
    if (city) fetchWeather(city);
  });
  document.getElementById('weather-search')?.addEventListener('keydown', e => {
    if (e.key === 'Enter') {
      const city = document.getElementById('weather-search').value.trim();
      if (city) fetchWeather(city);
    }
  });
  document.getElementById('weather-loc-btn')?.addEventListener('click', () => {
    if (!navigator.geolocation) {
      document.getElementById('weather-out').innerHTML = '<div class="wx-err">❌ உங்கள் browser location support செய்யவில்லை</div>';
      return;
    }
    document.getElementById('weather-out').innerHTML = '<div class="wx-load">📍 இடம் கண்டுபிடிக்கிறது...</div>';
    navigator.geolocation.getCurrentPosition(
      pos => fetchWeather(null, pos.coords.latitude, pos.coords.longitude),
      () => { document.getElementById('weather-out').innerHTML = '<div class="wx-err">❌ இடம் அனுமதி மறுக்கப்பட்டது</div>'; }
    );
  });

  // name / delete modal buttons
  document.getElementById('rn-close')?.addEventListener('click', closeRenameModal);
  document.getElementById('rn-cancel')?.addEventListener('click', closeRenameModal);
  document.getElementById('rn-save')?.addEventListener('click', doRename);
  document.getElementById('rn-input')?.addEventListener('keydown', e => {
    if (e.key === 'Enter') doRename();
    if (e.key === 'Escape') closeRenameModal();
  });

  // outside click
  document.addEventListener('click', e => {
    if (!e.target.closest('.model-wrap')) closeModelDrop();
    if (!e.target.closest('.lang-wrap')) closeLangDrop();
    if (!e.target.closest('#auth-area')) {
      document.getElementById('profile-drop')?.classList.remove('open');
    }
    ['sub-modal','crop-modal','weather-modal','rn-modal'].forEach(id => {
      const modal = document.getElementById(id);
      if (modal && e.target === modal) modal.style.display = 'none';
    });
  });

  // ESC
  document.addEventListener('keydown', e => {
    if (e.key === 'Escape') {
      ['sub-modal','crop-modal','weather-modal','rn-modal'].forEach(id => {
        const m = document.getElementById(id);
        if (m) m.style.display = 'none';
      });
      closeModelDrop();
      closeLangDrop();
    }
  });
      // Fertilizer OCR events
  const fertUploadBtn = document.getElementById('fert-upload-btn');
  const fertImageInput = document.getElementById('fert-image-input');
  const fertScanBtn = document.getElementById('fert-scan-btn');

  if (fertUploadBtn && fertImageInput) {
    fertUploadBtn.addEventListener('click', () => fertImageInput.click());

    fertImageInput.addEventListener('change', () => {
      const fileNameEl = document.getElementById('fert-file-name');
      const f = fertImageInput.files && fertImageInput.files[0];
      fileNameEl.textContent = f ? f.name : 'படம் இன்னும் தேர்வு செய்யப்படவில்லை';
    });
  }

  if (fertScanBtn) {
    fertScanBtn.addEventListener('click', runFertilizerOCR);
  }
}
function escapeHtml(str = '') {
  return String(str)
    .replaceAll('&', '&amp;')
    .replaceAll('<', '&lt;')
    .replaceAll('>', '&gt;')
    .replaceAll('"', '&quot;')
    .replaceAll("'", '&#039;');
}

function nl2br(str = '') {
  return String(str).replace(/\n/g, '<br>');
}