import { useState } from 'react';
import { render, screen, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { expect, it } from 'vitest';
import { SourceViewFilterPopover } from '../src/components/SourceViewFilterPopover';

it('单独隐藏来源时分类显示半选，批量恢复后关闭浮层并返回按钮', async () => {
  const user = userEvent.setup();
  function Filter() {
    const [hidden, setHidden] = useState(new Set<string>());
    return (
      <SourceViewFilterPopover
        categories={[{ id: 1, name: '通用', sort_order: 0 }]}
        channels={[]}
        extraSourcePairs={[
          { schoolTag: '通用', name: '学习通' },
          { schoolTag: '通用', name: 'QQ群' },
        ]}
        hiddenKeys={hidden}
        onChangeHiddenKeys={setHidden}
      />
    );
  }
  render(<Filter />);
  const trigger = screen.getByRole('button', { name: '来源筛选' });
  await user.tab();
  await user.keyboard('{Enter}');
  const popup = within(screen.getByRole('dialog', { name: '选择要查看的通知来源' }));
  await user.click(popup.getByRole('button', { name: '通用' }));
  const category = popup.getByLabelText('显示通用的全部来源');
  await user.click(popup.getByLabelText('学习通'));
  expect(category).toBePartiallyChecked();
  expect(trigger).toHaveTextContent('已隐藏 1');
  await user.click(category);
  expect(popup.getByLabelText('学习通')).toBeChecked();
  expect(category).toBeChecked();
  await user.keyboard('{Escape}');
  expect(trigger).toHaveFocus();
  expect(trigger).toHaveAccessibleName('来源筛选');
});
