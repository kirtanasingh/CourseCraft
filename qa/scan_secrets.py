import subprocess
import os

tracked_files = subprocess.check_output(['git', 'ls-files'], text=True).splitlines()
secret_names = ['GROQ_API_KEY', 'JWT_SECRET', 'REDIS_URL', 'DATABASE_URL', 'SUPABASE_KEY', 'TAVILY_API_KEY']

leaked_files = []
for tf in tracked_files:
    if 'node_modules' in tf or '.venv' in tf or not os.path.exists(tf) or tf.endswith(('.png', '.jpg', '.ico', '.docx', '.zip', '.pdf', '.example', '.md')):
        continue
    try:
        with open(tf, 'r', encoding='utf-8', errors='ignore') as f:
            for line_no, line in enumerate(f, 1):
                for s in secret_names:
                    if s in line and '=' in line:
                        parts = line.split('=', 1)
                        if parts[0].strip() == s:
                            val = parts[1].strip().strip('"').strip("'")
                            if val and not val.startswith(('os.getenv', 'process.env', 'your-', '<')):
                                leaked_files.append((tf, line_no, s))
    except Exception:
        pass

print(f"Total tracked files checked: {len(tracked_files)}")
print(f"Leaked secrets in tracked files: {len(leaked_files)}")
for tf, ln, s in leaked_files:
    print(f"  [SECURITY WARNING] Tracked file {tf}:{ln} assigns {s}")
