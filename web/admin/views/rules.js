import { html, mount } from '../admin.js';
import { renderSettings } from './settings-form.js';

export async function render(root) {
  mount(root, html`
    <div class="page-head"><div><h1>业务规则参数</h1><p>新鲜度、事件聚类、跨国匹配等判断规则的阈值。每项都有默认值，改过的可以一键恢复。</p></div></div>
    <div class="info-note">保存后本服务立即生效，worker 进程最多 10 秒后生效。参数只影响之后处理的文章；想让已入库的事件也按新参数重新聚类，
      到 <a href="#/tasks">采集与任务</a> 运行「重新打标」，不勾选大模型时不花钱。</div>
    <div id="form"></div>`);
  await renderSettings(root.querySelector('#form'), 'rules');
}
