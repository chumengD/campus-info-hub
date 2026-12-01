import { Plus, RefreshCw } from 'lucide-react';

export function HelpPage() {
  return (
    <article className="max-w-5xl mx-auto px-4 py-6 space-y-5 text-sm text-slate-700">
      <h1 className="text-xl font-bold text-slate-900">使用帮助</h1>

      <div className="grid gap-3 sm:grid-cols-2">
        <section className="rounded-xl border border-slate-200 bg-white p-5">
          <h2 className="flex items-center gap-2 font-semibold text-slate-900">
            <RefreshCw className="size-4" /> 同步渠道
          </h2>
          <p className="mt-3 leading-6">
            想看官网或 RSS 有没有新通知时，点击「同步渠道」。系统会立即检查已启用的网站和订阅源，并处理正在等待汇总的群消息。启用本地 WeFlow 轮询后，也会检查微信更新。
          </p>
          <p className="mt-2 leading-6">
            学习通由浏览器扩展定时采集，需要马上检查收件箱时，在扩展里点「立即同步学习通」。QQ 群消息由 NapCat 实时推送。
          </p>
        </section>
        <section className="rounded-xl border border-slate-200 bg-white p-5">
          <h2 className="flex items-center gap-2 font-semibold text-slate-900">
            <Plus className="size-4" /> 手动录入
          </h2>
          <p className="mt-3 leading-6">
            收到辅导员私聊或临时转发的通知时，点击「手动录入」，选择归属分类，填写来源名称，再粘贴正文并提交。系统会尝试提取标题、摘要和截止时间。
          </p>
          <p className="mt-2 leading-6">
            只有网页或公众号链接时，可以留空正文，让系统读取原文。若网页需要登录或抓取失败，直接粘贴文字即可。
          </p>
        </section>
      </div>

      <section className="rounded-xl border border-slate-200 bg-white p-5">
        <h2 className="font-semibold text-slate-900">在通知里找什么</h2>
        <dl className="mt-3 grid gap-y-3 leading-6 sm:grid-cols-[8rem_1fr]">
          <dt className="font-medium text-slate-900">需处理 / 公示声明</dt>
          <dd>要提交材料、报名或完成作业时，看「需处理」。获奖名单和结果公告通常在「公示声明」里。查找某条通知时，可以切到「全部」并搜索标题关键词。</dd>
          <dt className="font-medium text-slate-900">截止倒计时</dt>
          <dd>卡片右上角显示「剩余 3 天截止」或「已截止」等提醒。具体截止时刻列在发布时间旁；看到「时间待定」时，请打开通知核对原文。</dd>
          <dt className="font-medium text-slate-900">来源筛选</dt>
          <dd>学习通和 QQ 群默认在「通用」里，学校官网按学校分组。「来源筛选」控制当前看板显示哪些来源。要调整渠道归属或采集配置，请打开「渠道」。</dd>
          <dt className="font-medium text-slate-900">已读 / 已处理</dt>
          <dd>打开一条未读通知会将它标为已读。办完事项后，点击卡片左侧的圆圈标为已处理。要长期保留通知，点击书签保存。</dd>
        </dl>
      </section>
    </article>
  );
}
