---
title: គ្មានសិទ្ធិ
summary: មិនអាចអាន ឬសរសេរថតបាន។
---
## អត្ថន័យ

កម្មវិធី Docker ឬអ្នកប្រើ Oracle ក្នុងកុងតឺន័រ មិនមានសិទ្ធិប្រើថតមួយ។

## មូលហេតុដែលអាចមាន

- Docker Desktop មិនមានសិទ្ធិចែករំលែកថត។
- ថតជារបស់អ្នកប្រើផ្សេង ឬត្រូវបានការពារដោយប្រព័ន្ធ។
- ខាងក្នុងកុងតឺន័រ អ្នកប្រើ `oracle` គ្មានសិទ្ធិសរសេរនៅទីនោះ។

## ពិនិត្យដោយសុវត្ថិភាព

```bash
docker exec oracle12c ls -ld /opt/oracle/dpdump
```

## ដំណោះស្រាយ

- ប្រើថតក្នុងថតផ្ទាល់ខ្លួនរបស់អ្នក ឬថតដែលអ្នកបានបង្កើត មិនមែន `Program Files`, `Windows` ឬ `/System` ទេ។
- ក្នុង *Docker Desktop > Settings > Resources > File sharing* បន្ថែមថត បើមានបញ្ជីបែបនេះ។
- លើ Mac អនុញ្ញាតឱ្យ Docker ប្រើថតក្នុង *System Settings > Privacy & Security > Files and Folders*។
- សម្រាប់មូលដ្ឋានទិន្នន័យផ្ទាល់ សូមប្រើ Docker volume។

កុំដំណើរការ Docker ឬកម្មវិធីនេះជាអ្នកគ្រប់គ្រង (administrator) ដើម្បីជៀសវាងបញ្ហា ហើយកុំបើកថតសម្រាប់មនុស្សគ្រប់គ្នា។

## ក្នុង TUFU DB Tools

*Connections > Detect folder* អានការភ្ជាប់ថត ហើយសាកល្បងវា។
