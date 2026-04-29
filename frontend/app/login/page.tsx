import LoginCard from "@/components/auth/LoginCard";

export default function LoginPage() {
  return (
    <main className="min-h-screen flex items-center justify-center bg-gradient-app p-4">
      {/* Decorative blobs */}
      <div className="absolute top-[-80px] left-[-80px] w-80 h-80 rounded-full bg-white/10 blur-3xl pointer-events-none" />
      <div className="absolute bottom-[-60px] right-[-60px] w-96 h-96 rounded-full bg-accent-purple/20 blur-3xl pointer-events-none" />
      <LoginCard />
    </main>
  );
}
