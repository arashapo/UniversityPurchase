$p = Get-ItemProperty -Path 'Registry::HKEY_CURRENT_USER\Environment' -Name DJANGO_SECRET_KEY,DJANGO_DEBUG,DJANGO_ALLOWED_HOSTS,DJANGO_CSRF_ORIGINS -ErrorAction Stop
${env:DJANGO_SECRET_KEY} = $p.DJANGO_SECRET_KEY
${env:DJANGO_DEBUG} = $p.DJANGO_DEBUG
${env:DJANGO_ALLOWED_HOSTS} = $p.DJANGO_ALLOWED_HOSTS
${env:DJANGO_CSRF_ORIGINS} = $p.DJANGO_CSRF_ORIGINS
Set-Location 'D:\main po\drkhast kharid 01\v4'
& ".\.venv\Scripts\python.exe" manage.py check --deploy 2>&1
