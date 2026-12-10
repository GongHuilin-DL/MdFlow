# HTML 内嵌表单

MdFlow 默认允许标准 HTML 表单标签（`<form>` / `<input>` / `<select>` / `<textarea>` /
`<button>` / `<fieldset>` / `<details>`），但会清除 `<script>` 与 `on*` 事件属性。
在「设置 → 渲染」里可关闭，或显式开启「允许内嵌脚本」（仅用于自己写的可信笔记）。

## 一个可以直接在预览里填写的表单

<form>
  <fieldset>
    <legend>笔记信息登记</legend>
    <label for="f-title">标题</label>
    <input id="f-title" name="title" type="text" placeholder="例如：Git 常用命令" value="" />
    <br />
    <label for="f-cat">类别</label>
    <select id="f-cat" name="category">
      <option>技术</option>
      <option>生活</option>
      <option>读书</option>
    </select>
    <br />
    <label for="f-note">备注</label>
    <textarea id="f-note" name="note" rows="3" cols="40" placeholder="写点什么…"></textarea>
    <br />
    <label><input type="checkbox" name="star" checked /> 加星标</label>
    <button type="submit">提交（演示）</button>
  </fieldset>
</form>

<details>
  <summary>点击展开：为什么默认禁止脚本？</summary>
  <p>笔记文件可能来自他人或网页复制。允许内联脚本意味着打开一篇笔记就等于执行一段代码。
  本地工具默认做净化更稳妥；需要交互时再手动开启，并只打开自己写的内容。</p>
</details>

## 安全边界

| 元素 | 默认行为 |
| --- | --- |
| `<form>` / `<input>` / `<select>` / `<button>` | 允许，正常显示与填写 |
| `onclick` / `onload` 等事件属性 | 清除 |
| `<script>` / `<iframe>` | 清除 |
| `style` 属性 | 允许（DOMPurify 默认） |
| 勾选「允许内嵌脚本」后 | 不做净化，直接插入原文 |

> 预览里的表单提交会被前端拦截并提示「未配置提交动作」，不会真的发请求。
