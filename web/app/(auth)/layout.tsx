export default function AuthLayout({
  children,
}: {
  children: React.ReactNode;
}) {
  return (
    <div className="lk-entry lk-auth min-h-screen flex items-center justify-center bg-[var(--background)]">
      {children}
    </div>
  );
}
