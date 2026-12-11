const EMAIL_LOCAL_PATTERN =
  /^[A-Za-z0-9](?:[A-Za-z0-9._%+-]{0,62}[A-Za-z0-9])?$/;
const EMAIL_DOMAIN_LABEL_PATTERN = /^[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?$/;

export const COMMON_EMAIL_DOMAINS = new Set([
  // 国内主流邮箱
  "qq.com",
  "foxmail.com",
  "vip.qq.com",
  "163.com",
  "126.com",
  "yeah.net",
  "188.com",
  "vip.163.com",
  "vip.126.com",
  "sina.com",
  "sina.cn",
  "vip.sina.com",
  "sohu.com",
  "139.com",
  "189.cn",
  "wo.cn",
  "aliyun.com",
  "tom.com",
  "21cn.com",
  "88.com",
  "163.net",
  // 国际主流邮箱（含 Google、微软、Apple 等）
  "gmail.com",
  "googlemail.com",
  "outlook.com",
  "outlook.cn",
  "hotmail.com",
  "hotmail.cn",
  "live.com",
  "live.cn",
  "msn.com",
  "icloud.com",
  "me.com",
  "mac.com",
  "yahoo.com",
  "yahoo.com.cn",
  "yahoo.cn",
  "ymail.com",
  "proton.me",
  "protonmail.com",
  "pm.me",
  "yandex.com",
  "yandex.ru",
  "zoho.com",
  "zohomail.cn",
  "fastmail.com",
  "gmx.com",
  "aol.com",
]);

const ALLOWED_EMAIL_SUFFIXES = [".edu.cn", ".edu", ".ac.cn"] as const;

function isSupportedEmailDomain(domain: string): boolean {
  if (COMMON_EMAIL_DOMAINS.has(domain)) return true;
  const labels = domain.split(".");
  if (
    labels.length < 2 ||
    !labels.every((label) => EMAIL_DOMAIN_LABEL_PATTERN.test(label))
  ) {
    return false;
  }
  return ALLOWED_EMAIL_SUFFIXES.some(
    (suffix) => domain.endsWith(suffix) && domain.length > suffix.length,
  );
}

/** Returns a Chinese error message when invalid, or empty string when valid. */
export function validateRegistrationEmail(raw: string): string {
  const email = raw.trim();
  if (!email.includes("@")) {
    return "请使用常见邮箱地址注册（如 @qq.com、@163.com、@gmail.com、@outlook.com 等）。";
  }
  const atIndex = email.indexOf("@");
  const local = email.slice(0, atIndex);
  const domainRaw = email.slice(atIndex + 1);
  if (
    email.length > 128 ||
    domainRaw.includes("@") ||
    !EMAIL_LOCAL_PATTERN.test(local) ||
    local.includes("..")
  ) {
    return "邮箱格式不正确，请检查 @ 前后的字符（如 name@qq.com）。";
  }
  if (!isSupportedEmailDomain(domainRaw.toLowerCase())) {
    return "暂不支持该邮箱后缀，请使用常见邮箱（如 @qq.com、@163.com、@126.com、@gmail.com、@outlook.com、@hotmail.com、@icloud.com 或高校 .edu.cn 邮箱）。";
  }
  return "";
}
