const parent = {parks:'investment',research:'guides',procedures:'guides',events:'training'};
const section = location.pathname.split('/')[1];
for (const a of document.querySelectorAll('.product-header nav a')) {
  if(new URL(a.href).pathname === '/'+(Object.hasOwn(parent,section)?parent[section]:section)) a.setAttribute('aria-current','page');
}

async function connectAccount() {
  const links = document.querySelectorAll('[data-account-link]');
  if (!links.length) return;
  if (location.pathname === '/login') {
    for (const a of links) { a.href='/'; a.textContent='返回首页'; }
    return;
  }
  const response = await fetch('/api/auth/me',{cache:'no-store'});
  if (!response.ok) return;
  const {role} = await response.json();
  for (const a of links) {
    a.href = role === 'client' ? '/member' : '/team';
    a.textContent = role === 'client' ? '客户中心 →' : '团队中心 →';
  }
}
connectAccount().catch(()=>{});
