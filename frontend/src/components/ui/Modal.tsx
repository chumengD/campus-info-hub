import { useRef, type ReactNode } from 'react';
import * as Dialog from '@radix-ui/react-dialog';

interface Props {
  open: boolean;
  onClose: () => void;
  children: ReactNode;
  drawer?: boolean;
  className?: string;
}

export const ModalTitle = Dialog.Title;

export function Modal({ open, onClose, children, drawer, className = '' }: Props) {
  const opener = useRef<HTMLElement | null>(null);
  return (
    <Dialog.Root
      open={open}
      onOpenChange={(next) => {
        if (!next) onClose();
      }}
    >
      <Dialog.Portal>
        <Dialog.Overlay
          className={`fixed inset-0 z-50 ${drawer ? 'bg-black/30' : 'bg-black/40'}`}
        />
        <Dialog.Content
          aria-describedby={undefined}
          onOpenAutoFocus={() => {
            opener.current =
              document.activeElement instanceof HTMLElement ? document.activeElement : null;
          }}
          onCloseAutoFocus={(event) => {
            if (opener.current?.isConnected) {
              event.preventDefault();
              opener.current.focus();
            }
          }}
          onPointerDownOutside={(event) => {
            if (!drawer) event.preventDefault();
          }}
          className={`fixed z-50 bg-white ${
            drawer
              ? 'inset-y-0 right-0 flex w-full max-w-3xl flex-col overflow-hidden shadow-2xl'
              : 'left-1/2 top-1/2 max-h-[calc(100dvh-2rem)] w-[calc(100%-2rem)] -translate-x-1/2 -translate-y-1/2 overflow-y-auto rounded-2xl shadow-xl'
          } ${className}`}
        >
          {children}
        </Dialog.Content>
      </Dialog.Portal>
    </Dialog.Root>
  );
}
