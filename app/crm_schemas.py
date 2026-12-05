from typing import Literal
from pydantic import BaseModel, Field, model_validator

LeadStage = Literal['new','contacted','qualified','tour_scheduled','proposal','negotiation','won','lost']
LeadPriority = Literal['low','medium','high']

class LeadCreate(BaseModel):
    full_name: str = Field(min_length=2,max_length=120)
    email: str | None = None
    phone: str | None = None
    preferred_bedrooms: int | None = Field(default=None,ge=1,le=10)
    budget_min: int | None = Field(default=None,ge=0)
    budget_max: int | None = Field(default=None,ge=0)
    preferred_locality: str | None = Field(default=None,max_length=120)
    source: str = Field(default='Manual CRM entry',max_length=80)
    stage: LeadStage = 'new'
    priority: LeadPriority = 'medium'
    lead_score: int = Field(default=30,ge=0,le=100)
    assigned_to: str = Field(default='Unassigned',max_length=120)
    notes: str | None = Field(default=None,max_length=2000)

    @model_validator(mode='after')
    def validate_budget_range(self):
        if self.budget_min is not None and self.budget_max is not None and self.budget_max < self.budget_min:
            raise ValueError('budget_max must be greater than or equal to budget_min')
        if not self.email and not self.phone:
            raise ValueError('At least one email or phone contact is required')
        return self

class LeadUpdate(BaseModel):
    full_name: str | None = Field(default=None,min_length=2,max_length=120)
    email: str | None = None
    phone: str | None = None
    preferred_bedrooms: int | None = Field(default=None,ge=1,le=10)
    budget_min: int | None = Field(default=None,ge=0)
    budget_max: int | None = Field(default=None,ge=0)
    preferred_locality: str | None = Field(default=None,max_length=120)
    source: str | None = Field(default=None,max_length=80)
    stage: LeadStage | None = None
    priority: LeadPriority | None = None
    lead_score: int | None = Field(default=None,ge=0,le=100)
    assigned_to: str | None = Field(default=None,max_length=120)
    notes: str | None = Field(default=None,max_length=2000)

class TaskCreate(BaseModel):
    customer_id: str | None = None
    title: str = Field(min_length=3,max_length=200)
    due_at: str = Field(min_length=10,max_length=40)
    priority: LeadPriority = 'medium'
    assigned_to: str = Field(default='Unassigned',max_length=120)


class PropertyCreate(BaseModel):
    name: str = Field(min_length=2, max_length=160)
    locality: str = Field(min_length=2, max_length=120)
    address: str = Field(min_length=4, max_length=300)
    property_type: str = Field(default="Residential", min_length=2, max_length=60)
    description: str | None = Field(default=None, max_length=2000)


class UnitCreate(BaseModel):
    unit_code: str = Field(min_length=1, max_length=40)
    bedrooms: int = Field(ge=1, le=10)
    bathrooms: int = Field(ge=1, le=10)
    area_sqft: int = Field(ge=1, le=100000)
    monthly_rent: int = Field(ge=0, le=100000000)
    availability: Literal["available", "reserved", "occupied", "maintenance"] = "available"
    floor_number: int | None = Field(default=None, ge=-10, le=300)
