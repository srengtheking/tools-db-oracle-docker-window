"""English source text -> Khmer. Anything without a translation stays in English."""

LANG = "en"
KM = {
    "Overview": "ទិដ្ឋភាពទូទៅ", "Dashboard": "ផ្ទាំងគ្រប់គ្រង", "Docker Management": "ការគ្រប់គ្រង Docker", "Containers": "កុងតឺន័រ",
    "Create Container": "បង្កើតកុងតឺន័រ", "Docker Images": "រូបភាព Docker", "Import Image": "នាំចូលរូបភាព", "Pull Image": "ទាញយករូបភាព",
    "Volumes": "វ៉ូលុម", "Networks": "បណ្តាញ", "Docker Settings": "ការកំណត់ Docker", "Oracle Database": "មូលដ្ឋានទិន្នន័យ Oracle",
    "Database Connections": "ការតភ្ជាប់មូលដ្ឋានទិន្នន័យ", "Database Explorer": "កម្មវិធីរុករកទិន្នន័យ", "Users and Schemas": "អ្នកប្រើ និងស្គីម៉ា",
    "Tablespaces": "Tablespace", "SQL Workspace": "កន្លែងសរសេរ SQL", "Database Health": "សុខភាពមូលដ្ឋានទិន្នន័យ",
    "Character Set and Unicode": "សំណុំតួអក្សរ និងយូនីកូដ", "Backup and Restore": "បម្រុងទុក និងស្តារ", "Backup Database": "បម្រុងទុកទិន្នន័យ",
    "Restore Database": "ស្តារទិន្នន័យ", "Dump File Manager": "គ្រប់គ្រងឯកសារ Dump", "Schema Migration": "ផ្ទេរស្គីម៉ា",
    "Backup Scheduler": "កាលវិភាគបម្រុងទុក", "Job History": "ប្រវត្តិការងារ", "Monitoring": "ការត្រួតពិនិត្យ",
    "Docker Resource Monitor": "ធនធាន Docker", "Active Sessions": "សម័យសកម្ម", "Storage Monitor": "ការផ្ទុក", "Archive Log Monitor": "Archive Log",
    "Performance Monitor": "ដំណើរការ", "System": "ប្រព័ន្ធ", "System Logs": "កំណត់ហេតុប្រព័ន្ធ", "Error Diagnostics": "វិភាគកំហុស",
    "Notifications": "ការជូនដំណឹង", "Settings": "ការកំណត់", "About TUFU DB Tools": "អំពី TUFU DB Tools", "Oracle Management Studio": "ស្ទូឌីយោគ្រប់គ្រង Oracle",
    "Refresh": "ផ្ទុកឡើងវិញ", "Start": "ចាប់ផ្តើម", "Stop": "បញ្ឈប់", "Restart": "ចាប់ផ្តើមឡើងវិញ", "Save": "រក្សាទុក", "Cancel": "បោះបង់", "Delete": "លុប",
    "Search": "ស្វែងរក", "Next": "បន្ទាប់", "Back": "ថយក្រោយ", "Connect": "តភ្ជាប់", "Test connection": "សាកល្បងការតភ្ជាប់", "New": "ថ្មី", "Edit": "កែប្រែ",
    "Start backup": "ចាប់ផ្តើមបម្រុងទុក", "Start restore": "ចាប់ផ្តើមស្តារ", "Open folder": "បើកថត", "Browse": "រកមើល", "Close": "បិទ",
    "Create Oracle Container": "បង្កើតកុងតឺន័រ Oracle", "Import Docker Image": "នាំចូលរូបភាព Docker", "New Backup": "បម្រុងទុកថ្មី", "Run Health Check": "ពិនិត្យសុខភាព",
    "Open Dump Folder": "បើកថត Dump", "Connect Database": "តភ្ជាប់មូលដ្ឋានទិន្នន័យ", "Start Database": "ចាប់ផ្តើមមូលដ្ឋានទិន្នន័យ", "Quick actions": "សកម្មភាពរហ័ស",
    "Connections": "ការតភ្ជាប់", "Explorer": "រុករកទិន្នន័យ", "Khmer and Unicode": "ខ្មែរ និងយូនីកូដ", "Back Up": "បម្រុងទុក", "Restore": "ស្តារ",
    "Dump Files": "ឯកសារ Dump", "Schedules": "កាលវិភាគ", "Docker": "Docker", "Images": "រូបភាព", "Logs": "កំណត់ហេតុ", "About": "អំពី",
    "Recent activity": "សកម្មភាពថ្មីៗ", "Language": "ភាសា", "Theme": "រូបរាង", "Active jobs": "ការងារសកម្ម",
}


def set_language(code: str):
    global LANG
    LANG = code


def t(text: str) -> str:
    return KM.get(text, text) if LANG == "km" else text
