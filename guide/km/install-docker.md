---
title: ដំឡើង Docker Desktop
summary: ត្រូវការតែសម្រាប់មូលដ្ឋានទិន្នន័យលើកុំព្យូទ័ររបស់អ្នក។
---
រំលងប្រធានបទនេះ បើអ្នកភ្ជាប់តែទៅមូលដ្ឋានទិន្នន័យលើកុំព្យូទ័រផ្សេង។

## ដំឡើង

1. ទាញយក Docker Desktop ពី [docker.com](https://www.docker.com/products/docker-desktop/) ហើយដំឡើងវា។
2. បើកវា ហើយរង់ចាំរហូតដល់វាប្រាប់ថា engine កំពុងដំណើរការ។
3. ក្នុង TUFU DB Tools បើក **ស្ថានភាព Docker** (Docker Status)។ វាបង្ហាញកំណែ អង្គចងចាំ និងថាតើ Oracle អាចដំណើរការបានឬទេ។

::: windows
Docker Desktop ប្រើ WSL 2 ឬ Hyper-V។ បើវាសុំ WSL 2 សូមធ្វើតាមការណែនាំរបស់វា ហើយចាប់ផ្តើមកុំព្យូទ័រឡើងវិញ។ Virtualization ត្រូវតែបើកក្នុង BIOS។ សូមប្រើ **Linux containers**៖ រូបភាព Oracle មិនដំណើរការជា Windows container ទេ។
:::

::: macos
ជ្រើសឯកសារ Docker Desktop សម្រាប់ឈីបរបស់អ្នក៖ *Apple silicon* ឬ *Intel chip*។ Docker សុំពាក្យសម្ងាត់របស់អ្នកដើម្បីដំឡើងកម្មវិធីជំនួយ។
:::

## ផ្តល់អង្គចងចាំគ្រប់គ្រាន់ដល់ Docker

បើក *Docker Desktop > Settings > Resources*។ មូលដ្ឋានទិន្នន័យ Oracle មួយត្រូវការយ៉ាងតិច 2 GB។ 4 GB គឺស្រួលជាង។ ជាមួយ WSL 2 ដែនកំណត់ត្រូវបានកំណត់ដោយ Windows ហើយគ្មានរបារសម្រាប់កែទេ។

TUFU DB Tools មិនដែលផ្លាស់ប្តូរការកំណត់របស់ Docker Desktop ទេ។
