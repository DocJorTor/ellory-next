from pydantic import BaseModel, Field


class RefinedIdea(BaseModel):
    title: str = Field(description="A concise product name or working title.")
    target_audience: str = Field(
        description="The primary audience for this product. Who feels the pain, who pays, who benefits."
    )
    core_problem: str = Field(
        description="The single most important problem this product solves, stated in one or two sentences."
    )
    key_risks: list[str] = Field(
        description="Top 3-5 risks to the product succeeding (market, technical, behavioral, or regulatory).",
        min_length=1,
    )
    improvements: list[str] = Field(
        description="Specific ways the raw idea can be sharpened or improved to increase success odds.",
        min_length=1,
    )
    scope: str = Field(
        description="A crisp scope statement for the MVP: what's in, what's explicitly out."
    )
