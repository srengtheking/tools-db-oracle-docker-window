---
title: រូបភាពសម្រាប់អង្គដំណើរការផ្សេង
summary: រូបភាព Intel លើកុំព្យូទ័រ ARM ឬផ្ទុយមកវិញ។
---
## អត្ថន័យ

រូបភាពនីមួយៗត្រូវបានបង្កើតសម្រាប់ប្រភេទ processor មួយ។ សារដូចជា `exec format error` ឬ `requested image's platform (linux/amd64) does not match the detected host platform (linux/arm64/v8)` ប្រាប់ថារូបភាព និងកុំព្យូទ័រមិនត្រូវគ្នា។

## មូលហេតុដែលអាចមាន

- រូបភាព Oracle សម្រាប់ Intel (`amd64`) លើ Mac ដែលមាន Apple Silicon (`arm64`)។
- រូបភាពត្រូវបាននាំចេញលើកុំព្យូទ័រប្រភេទផ្សេង។

## ពិនិត្យដោយសុវត្ថិភាព

```bash
docker image inspect --format "{{.Os}}/{{.Architecture}}" yourname/oracle19c:tag
docker version --format "{{.Server.Arch}}"
```

លទ្ធផលទាំងពីរគួរតែជា processor ដូចគ្នា។

## ដំណោះស្រាយ

ប្រើមូលដ្ឋានទិន្នន័យលើកុំព្យូទ័រផ្សេង ឬរូបភាពសម្រាប់ processor របស់អ្នក។ Emulation អាចធ្វើបាន ប៉ុន្តែមិនគួរឱ្យទុកចិត្តទេ៖ សូមអាន [Oracle លើ Apple Silicon](apple-silicon)។

## ក្នុង TUFU DB Tools

*Create Container* ប្រៀបធៀបទាំងពីរ ហើយព្រមានមុនពេលបង្កើតអ្វីមួយ។
