"""Install authored fictional history; never reset or overwrite a dataset."""
import argparse
from datetime import date
from sqlalchemy.orm import Session
from hr_platform.database import get_database_engine
from hr_platform.demo.showcase import install_showcase


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--owner-email",required=True,help="Existing active HR author")
    parser.add_argument("--acknowledge-synthetic",action="store_true",help="Only authored fictional data in a separate demo database")
    parser.add_argument("--as-of",type=date.fromisoformat,help="UTC scenario date, default today; cannot be in the future")
    args=parser.parse_args()
    with Session(get_database_engine()) as database:
        result=install_showcase(database,args.owner_email,acknowledged=args.acknowledge_synthetic,anchor_date=args.as_of)
    print("Fictional company installed" if result["created"] else "Showcase already installed; HR work and original dates preserved")
    print("Scenario date:",result["anchor_date"])


if __name__=="__main__":
    main()
