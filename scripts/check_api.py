import os,sys
sys.path.append(os.path.abspath(os.path.join(os.path.dirname(__file__), '..')))
from app.database.session import SessionLocal
from app.repositories.package_repository import PackageRepository

session=SessionLocal()
repo=PackageRepository(session)
items,total=repo.search()
print('total',total)
print('first', items[0].title if items else 'none')
