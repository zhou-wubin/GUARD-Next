const loginForm = document.getElementById('loginForm');
const loginError = document.getElementById('loginError');
const loginButton = document.getElementById('loginBtn');
const dialog = document.getElementById('registrationDialog');
const registrationForm = document.getElementById('registrationForm');
const registrationError = document.getElementById('registrationError');
const success = document.getElementById('registrationSuccess');
const query = new URLSearchParams(location.search);

function nextUrl(role) {
  const next = query.get('next') || '';
  const fallback = role === 'client' ? '/member' : '/team';
  if (!next.startsWith('/') || next.startsWith('//') || next.includes('\\')) return fallback;
  const target = new URL(next, location.origin);
  if (target.origin !== location.origin) return fallback;
  if (!target.hash) target.hash = location.hash;
  if (target.pathname === '/member') return target.pathname + target.search + target.hash;
  if (role === 'client') return fallback;
  if (['/', '/index.html', '/team'].includes(target.pathname)) return '/team' + target.hash;
  if (['admin','operator'].includes(role) && ['/admin','/admin/','/admin/index.html','/docs','/redoc','/openapi.json'].includes(target.pathname))
    return target.pathname + target.search + target.hash;
  return fallback;
}

async function post(path, body, fallback) {
  const response = await fetch(path, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json', 'X-QS': '1' },
    body: JSON.stringify(body),
  });
  if (response.ok) return path === '/api/auth/login' ? response.json() : null;
  const error = await response.json().catch(() => null);
  throw new Error(typeof error?.detail === 'string' ? error.detail : fallback);
}

loginForm.addEventListener('submit', async (event) => {
  event.preventDefault();
  loginError.hidden = true;
  loginButton.disabled = true;
  loginButton.textContent = '登录中…';
  try {
    const account = await post('/api/auth/login', Object.fromEntries(new FormData(loginForm)), '登录失败，请重试。');
    location.replace(nextUrl(account.role));
  } catch (error) {
    loginError.textContent = error.message;
    loginError.hidden = false;
    loginButton.disabled = false;
    loginButton.textContent = '登录';
  }
});

document.getElementById('openRegistration').addEventListener('click', () => dialog.showModal());
const closeButton = dialog.querySelector('.access-close');
closeButton.addEventListener('click', () => dialog.close());
document.getElementById('closeRegistrationSuccess').addEventListener('click', () => dialog.close());
dialog.addEventListener('cancel', (event) => {
  if (registrationForm.getAttribute('aria-busy') === 'true') event.preventDefault();
});
dialog.addEventListener('close', () => {
  registrationForm.reset();
  registrationError.hidden = true;
  registrationForm.hidden = false;
  success.hidden = true;
  dialog.setAttribute('aria-labelledby', 'registrationTitle');
});
registrationForm.addEventListener('submit', async (event) => {
  event.preventDefault();
  registrationError.hidden = true;
  const { password_confirmation, ...body } = Object.fromEntries(new FormData(registrationForm));
  if (body.password !== password_confirmation) {
    registrationError.textContent = '两次输入的密码不一致。';
    registrationError.hidden = false;
    registrationForm.elements.password_confirmation.focus();
    return;
  }
  const button = event.submitter;
  button.disabled = closeButton.disabled = true;
  registrationForm.setAttribute('aria-busy', 'true');
  try {
    await post('/api/auth/registration-requests', body, '申请未提交，请检查所填信息后重试。');
    registrationForm.reset();
    registrationForm.hidden = true;
    success.hidden = false;
    dialog.setAttribute('aria-labelledby', 'registrationSuccessTitle');
    document.getElementById('registrationSuccessTitle').focus();
  } catch (error) {
    registrationError.textContent = error.message;
    registrationError.hidden = false;
  } finally {
    button.disabled = closeButton.disabled = false;
    registrationForm.removeAttribute('aria-busy');
  }
});
if (query.get('register') === '1') dialog.showModal();

const purpose = document.getElementById('login-purpose');
const destination = query.get('next') || '';
if (purpose && destination.startsWith('/member')) {
  purpose.hidden=false;
  purpose.textContent=destination.includes('#notices') ? '登录后继续查看采购公告，具体内容按账号权限开放。'
    : destination.includes('#services') ? '登录后继续查看或提交服务需求。' : '登录后继续进入客户中心。';
}
