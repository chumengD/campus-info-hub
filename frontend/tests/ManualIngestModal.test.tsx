import { useState } from 'react';
import { render, screen, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { expect, it, vi } from 'vitest';
import { ManualIngestModal } from '../src/components/ManualIngestModal';
import { api } from '../src/api';

function setup() {
  const created = vi.fn();
  function Form() {
    const [open, setOpen] = useState(false);
    return (
      <>
        <button onClick={() => setOpen(true)}>手动录入</button>
        <ManualIngestModal
          open={open}
          categories={[{ id: 1, name: '通用', sort_order: 0 }]}
          onClose={() => setOpen(false)}
          onCreated={created}
        />
      </>
    );
  }
  render(<Form />);
  return {
    user: userEvent.setup(),
    created,
    opener: screen.getByRole('button', { name: '手动录入' }),
  };
}

it('支持键盘打开、关闭并返回录入按钮，取消后保留草稿', async () => {
  const { user, opener } = setup();
  await user.tab();
  await user.keyboard('{Enter}');
  const form = within(screen.getByRole('dialog', { name: '手动录入通知 / 链接' }));
  await user.type(form.getByLabelText('正文内容'), '明天交实验报告');
  await user.keyboard('{Escape}');
  expect(screen.queryByRole('dialog')).not.toBeInTheDocument();
  expect(opener).toHaveFocus();
  await user.keyboard('{Enter}');
  expect(screen.getByLabelText('正文内容')).toHaveValue('明天交实验报告');
});

it('重复录入可修正后再提交，成功后关闭并通知看板刷新', async () => {
  const ingest = vi
    .spyOn(api, 'manualIngest')
    .mockResolvedValueOnce({ status: 'duplicate_raw' })
    .mockResolvedValueOnce({ status: 'created' });
  const { user, opener, created } = setup();
  await user.click(opener);
  await user.type(screen.getByLabelText('正文内容'), '实验报告');
  await user.click(screen.getByRole('button', { name: '提交' }));
  expect(await screen.findByText(/无需重复添加/)).toBeVisible();
  expect(created).not.toHaveBeenCalled();
  await user.type(screen.getByLabelText('正文内容'), '延期至周五');
  await user.click(screen.getByRole('button', { name: '提交' }));
  expect(ingest).toHaveBeenLastCalledWith(
    expect.objectContaining({ school_tag: '通用', content: '实验报告延期至周五' }),
  );
  expect(created).toHaveBeenCalledOnce();
  expect(screen.queryByRole('dialog')).not.toBeInTheDocument();
});
