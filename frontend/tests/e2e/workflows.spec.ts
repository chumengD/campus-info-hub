import { expect, test } from '@playwright/test';

test('键盘录入通知、查看详情、保存，并持久化来源筛选', async ({ page }) => {
  await page.goto('/');
  const opener = page.getByRole('button', { name: '手动录入', exact: true });
  await opener.focus();
  await page.keyboard.press('Enter');
  const form = page.getByRole('dialog', { name: '手动录入通知 / 链接' });
  const title = '物理实验报告提交通知';
  await form.getByRole('button', { name: '提交' }).focus();
  await page.keyboard.press('Tab');
  await expect(form.getByRole('button', { name: '关闭录入窗口' })).toBeFocused();
  await form.getByLabel('归属分类').selectOption({ label: '通用' });
  await form.getByLabel('标题').fill(title);
  await form.getByLabel('正文内容').fill('请于2030年11月25日20:00前提交物理实验报告。');
  await form.getByRole('button', { name: '提交' }).click();
  await expect(form).toBeHidden();
  await expect(opener).toBeFocused();

  const card = page.getByRole('button', { name: title, exact: true });
  await expect(card).toBeVisible();
  await card.focus();
  await page.keyboard.press('Enter');
  const drawer = page.getByRole('dialog', { name: '通知详情' });
  await expect(drawer.getByRole('heading', { name: title })).toBeVisible();
  await drawer.getByRole('button', { name: '编辑' }).click();
  await drawer.getByLabel('摘要').fill('带上实验数据');
  await drawer.getByRole('button', { name: '保存', exact: true }).last().click();
  await expect(drawer.getByLabel('摘要')).toBeHidden();
  await page.keyboard.press('Escape');
  await expect(card).toBeFocused();
  await page.keyboard.press('Shift+F10');
  await expect(page.getByRole('menu')).toBeVisible();
  await page.keyboard.press('Escape');
  await expect(card).toBeFocused();
  await card.click({ button: 'right' });
  const menu = page.getByRole('menu');
  await expect(menu).toBeVisible();
  await page.keyboard.press('ArrowDown');
  await expect(menu.locator(':focus')).toHaveRole('menuitem');
  await menu.getByRole('menuitem', { name: '保存通知（不过期）' }).click();
  await expect(page.getByRole('article').getByText('已保存', { exact: true })).toBeVisible();

  const filter = page.getByRole('button', { name: /来源筛选/ });
  await filter.click();
  const popover = page.getByRole('dialog', { name: '选择要查看的通知来源' });
  await popover.getByRole('button', { name: '通用' }).click();
  await popover.getByRole('checkbox', { name: '手动录入', exact: true }).uncheck();
  await page.keyboard.press('Escape');
  await expect(filter).toBeFocused();
  await page.reload();
  await expect(filter).toContainText('已隐藏 1');
  await expect(page.getByText('当前筛选下暂无通知')).toBeVisible();
  await filter.click();
  await page.getByRole('button', { name: '全选', exact: true }).click();
  await page.keyboard.press('Escape');
  await expect(card).toBeVisible();
});

test('渠道编辑、开关、设置和帮助页可以通过主导航访问', async ({ page }) => {
  await page.goto('/');
  const nav = page.getByRole('navigation', { name: '主导航' });
  await nav.getByRole('button', { name: '渠道' }).click();
  const category = page.getByRole('button', { name: '通用', exact: true });
  await category.focus();
  await page.keyboard.press('Space');
  await expect(category).toHaveAttribute('aria-expanded', 'true');
  const channel = page.getByRole('switch', { name: '学习通收件箱采集' });
  await expect(channel).toBeChecked();
  await channel.focus();
  await page.keyboard.press('Space');
  await expect(channel).not.toBeChecked();
  const add = page
    .locator('section')
    .filter({ has: category })
    .getByRole('button', { name: '添加源' });
  await add.click();
  const dialog = page.getByRole('dialog', { name: '添加信息源' });
  await dialog.getByLabel('来源名称').fill('课程订阅');
  await dialog.getByLabel('类型').selectOption('rss');
  await dialog.getByLabel('列表网址 / RSS 链接').fill('https://example.org/course.xml');
  await dialog.getByRole('button', { name: '保存' }).click();
  await expect(add).toBeFocused();
  await expect(page.getByRole('switch', { name: '课程订阅采集' })).toBeChecked();
  await nav.getByRole('button', { name: '设置' }).click();
  await expect(page.getByLabel('API Base URL')).toBeVisible();
  await page.getByLabel('Model', { exact: true }).fill('local-test-model');
  await page.getByRole('button', { name: '保存设置' }).click();
  await expect(page.getByText('已保存', { exact: true })).toBeVisible();
  await nav.getByRole('button', { name: '帮助' }).click();
  await expect(page.getByRole('heading', { name: '使用帮助' })).toBeVisible();
  await expect(nav.getByRole('button', { name: '帮助' })).toHaveAttribute('aria-current', 'page');
  await nav.getByRole('button', { name: '设置' }).click();
  await expect(page.getByLabel('Model', { exact: true })).toHaveValue('local-test-model');
});
