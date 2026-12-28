---
title: សុខភាព និងការតាមដាន
summary: តើមូលដ្ឋានទិន្នន័យដំណើរការល្អឬទេ ហើយអ្នកណាកំពុងរង់ចាំអ្នកណា?
---
ទំព័រទាំងពីរអានតែប៉ុណ្ណោះ។ វាប្រើ view ដែលមិនត្រូវការកញ្ចប់អាជ្ញាប័ណ្ណ Oracle បន្ថែម។

## សុខភាពមូលដ្ឋានទិន្នន័យ

ចុច **Run Health Check**។ វាមើល instance, session ដែលរង់ចាំ lock, tablespace ពេញ, វត្ថុមិនត្រឹមត្រូវ, pluggable database, archive log, recovery area និងសំណុំតួអក្សរ។

បន្ទាត់ដែលសរសេរ *warning* មានន័យថាគួរពិនិត្យមើល ហើយ *fail* មានន័យថាត្រូវការជួសជុលឆាប់ៗ។ *This user may not read …* មិនមែនជាកំហុសរបស់មូលដ្ឋានទិន្នន័យទេ៖ អ្នកប្រើមានសិទ្ធិតិចពេកដើម្បីមើលវា។

## ការតាមដានមូលដ្ឋានទិន្នន័យ

| ផ្ទាំង | អ្វីដែលវាបង្ហាញ |
|---|---|
| Active Sessions | អ្នកណាភ្ជាប់ ពួកគេរង់ចាំអ្វី និងអ្នកណាទប់ស្កាត់ពួកគេ |
| Storage | Tablespace ពេញប៉ុណ្ណា |
| Archive Log | របៀប archive គោលដៅ និង recovery area |
| Performance | ចំនួនតាំងពីពេលចាប់ផ្តើម និងក្នុងមួយវិនាទីឥឡូវនេះ |

ទំព័រផ្ទុកឡើងវិញដោយខ្លួនឯងតែពេលអ្នកមើលវា។ បិទ **Refresh automatically** ដើម្បីរក្សារូបភាពឱ្យនៅស្ងៀម។

## Session មួយត្រូវបានទប់ស្កាត់

ជួរឈរ *Blocked by* មាន SID របស់ session ដែលកាន់ lock។ ជាធម្មតា នរណាម្នាក់បានប្តូរជួរដេក ហើយមិនទាន់ចុច *Commit* ឬ *Rollback* ទេ។ សូមសួរអ្នកនោះជាមុនសិន។ កម្មវិធីមិនបញ្ចប់ session របស់អ្នកដទៃទេ។

```sql
SELECT sid, serial#, username, blocking_session, event, seconds_in_wait
FROM   v$session
WHERE  blocking_session IS NOT NULL;
```

## Recovery area ជិតពេញ

កុំលុប archive log ដោយដៃ។ សូមអាន [ORA-00257](ora-00257)។
