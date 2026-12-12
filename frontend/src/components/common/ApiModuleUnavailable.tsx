import React from 'react';

type ApiModuleUnavailableProps = {
  moduleName: string;
};

export const ApiModuleUnavailable: React.FC<ApiModuleUnavailableProps> = ({ moduleName }) => (
  <section
    role="alert"
    aria-live="polite"
    className="mx-auto max-w-3xl rounded-2xl border border-amber-400/40 bg-amber-400/10 p-6 text-[#F4F3F8]"
    dir="rtl"
  >
    <h2 className="text-base font-bold text-amber-100">{moduleName} هنوز به API متصل نشده است.</h2>
    <p className="mt-3 text-sm leading-7 text-amber-50/90">
      برای جلوگیری از نمایش یا ثبت اطلاعات غیرواقعی، این بخش در نسخه متصل به پایگاه داده غیرفعال است.
      پس از تکمیل اتصال و آزمون API این بخش فعال خواهد شد.
    </p>
    <p className="mt-2 text-xs leading-6 text-amber-100/70">
      هیچ داده‌ای در این صفحه به‌صورت محلی یا نمایشی ساخته یا ذخیره نمی‌شود.
    </p>
  </section>
);
