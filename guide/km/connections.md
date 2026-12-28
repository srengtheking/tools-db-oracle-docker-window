---
title: ភ្ជាប់ទៅមូលដ្ឋានទិន្នន័យ
summary: ម៉ាស៊ីន ច្រក ឈ្មោះ service ពាក្យសម្ងាត់ និងការសាកល្បង។
---
![ទំព័រការតភ្ជាប់](connections.jpg)

## បង្កើតការតភ្ជាប់

1. បើក **ការតភ្ជាប់** (Connections) ហើយចុច **New connection**។
2. បំពេញ៖

   | ប្រអប់ | ឧទាហរណ៍ | អត្ថន័យ |
   |---|---|---|
   | Host | `localhost` | កុំព្យូទ័រដែលមានមូលដ្ឋានទិន្នន័យ |
   | Port | `1521` | ច្រករបស់ Oracle listener |
   | Service name or SID | `ORCLPDB1` | មូលដ្ឋានទិន្នន័យនៅពីក្រោយ listener |
   | Username | `system` | អ្នកប្រើមូលដ្ឋានទិន្នន័យ |

3. សម្រាប់មូលដ្ឋានទិន្នន័យក្នុង Docker បើក *Docker container and dump folder* ជ្រើសកុងតឺន័រ ហើយចុច **Detect folder**។
4. ចុច **Test connection**។ វាចូលពិតប្រាកដ ហើយបង្ហាញកំណែ។
5. ចុច **Save** រួច **Use this connection**។

## Service ឬ SID

ប្រើ **ឈ្មោះ service**។ Pluggable database អាចភ្ជាប់បានតែតាមឈ្មោះ service ប៉ុណ្ណោះ ឧទាហរណ៍ `ORCLPDB1`។

## កន្លែងរក្សាពាក្យសម្ងាត់

::: windows
ក្នុង Windows Credential Manager ដែលបានអ៊ិនគ្រីបសម្រាប់គណនី Windows របស់អ្នក។
:::

::: macos
ក្នុង macOS Keychain ដែលបានអ៊ិនគ្រីបសម្រាប់គណនី Mac របស់អ្នក។
:::

វាមិនត្រូវបានសរសេរទៅក្នុងឯកសារការកំណត់ កំណត់ហេតុ ឬឯកសារនាំចេញទេ។

## ការពារមូលដ្ឋានទិន្នន័យសំខាន់

- **Environment: Production** សួរឈ្មោះមុនពេលផ្លាស់ប្តូរ។
- **Read-only** រារាំងការផ្លាស់ប្តូរទាំងអស់ដែលធ្វើដោយកម្មវិធីនេះ។

## ពេលមិនដំណើរការ

សូមអាន [ORA-01017](ora-01017), [ORA-12514](ora-12514) ឬ [ORA-12541](ora-12541)។
