import type { PropsWithChildren, ReactNode } from 'react';

type Props = PropsWithChildren<{
  title: string;
  description: string;
  caption: ReactNode;
}>;

export function AccountFrame({ title, description, caption, children }: Props) {
  return (
    <div className="mx-auto max-w-[1000px] px-4 py-5 sm:px-6 md:py-10">
      <div className="sheet grid overflow-hidden md:grid-cols-[46%_54%]">
        <aside className="atlas hidden md:flex flex-col justify-between p-8 lg:p-10 text-paper">
          <div className="flex items-center gap-3">
            <span className="w-8 h-px bg-bronze" />
            <span className="eyebrow">Telangana · District atlas</span>
          </div>
          <img alt="" src="/telangana.svg" className="my-6 mx-auto w-full max-w-[330px]" />
          <p className="font-display text-3xl lg:text-4xl leading-tight">{caption}</p>
        </aside>
        <div className="account-form w-full max-w-[464px] mx-auto min-w-0 self-center p-5 sm:p-8 space-y-5">
          <header>
            <h1 className="font-display text-ink">{title}</h1>
            <p className="mt-2 text-sm leading-relaxed text-slate-600">{description}</p>
          </header>
          {children}
        </div>
      </div>
    </div>
  );
}
