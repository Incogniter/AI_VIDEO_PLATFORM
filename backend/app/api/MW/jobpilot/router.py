from fastapi import (
    APIRouter,
    Depends,
    File,
    Form,
    UploadFile,
    status,
)

from sqlalchemy.orm import Session

from app.api.MW.auth.service import require_permissions

from app.api.MW.jobpilot.service import (
    delete_original_resume,
    delete_tailored_resume,
    get_original_resume,
    list_tailored_resumes,
    put_original_resume,
    put_tailored_resume,
)

from app.db.session import get_db


router = APIRouter(
    prefix="/jobpilot",
    tags=["JobPilot"],
)


# ---------------------------------------------------------
# ORIGINAL RESUME
# ---------------------------------------------------------

@router.get("/resume")
def read_original_resume(
    user: dict = Depends(
        require_permissions("jobpilot:access")
    ),
    db: Session = Depends(get_db),
):

    return {
        "resume": get_original_resume(
            db,
            str(user["id"])
        )
    }


@router.post(
    "/resume",
    status_code=status.HTTP_200_OK,
)
async def upload_original_resume(
    file: UploadFile = File(...),
    user: dict = Depends(
        require_permissions("jobpilot:access")
    ),
    db: Session = Depends(get_db),
):

    return {
        "resume": await put_original_resume(
            db,
            str(user["id"]),
            file
        )
    }


@router.delete("/resume")
def remove_original_resume(
    user: dict = Depends(
        require_permissions("jobpilot:access")
    ),
    db: Session = Depends(get_db),
):

    return delete_original_resume(
        db,
        str(user["id"])
    )


# ---------------------------------------------------------
# TAILORED RESUMES
# ---------------------------------------------------------

@router.get("/resumes/tailored")
def read_tailored_resumes(
    user: dict = Depends(
        require_permissions("jobpilot:access")
    ),
    db: Session = Depends(get_db),
):

    return {
        "resumes": list_tailored_resumes(
            db,
            str(user["id"])
        )
    }


@router.post(
    "/resumes/tailored",
    status_code=status.HTTP_201_CREATED,
)
async def upload_tailored_resume(
    file: UploadFile = File(...),
    company_name: str = Form(...),
    job_id: str = Form(...),
    user: dict = Depends(
        require_permissions("jobpilot:access")
    ),
    db: Session = Depends(get_db),
):

    return {
        "resume": await put_tailored_resume(
            db,
            str(user["id"]),
            file,
            company_name,
            job_id,
        )
    }
@router.delete("/resumes/tailored/{resume_id}")
def remove_tailored_resume(
    resume_id: str,
    user: dict = Depends(
        require_permissions("jobpilot:access")
    ),
    db: Session = Depends(get_db),
):
    return delete_tailored_resume(
        db,
        str(user["id"]),
        resume_id,
    )