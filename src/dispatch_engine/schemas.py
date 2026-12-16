from typing import Annotated, Literal
from pydantic import BaseModel, ConfigDict, Field, model_validator
from .domain import Order, Vehicle, Problem

class StrictModel(BaseModel):
    model_config = ConfigDict(extra='forbid', allow_inf_nan=False, strict=True)

class OrderInput(StrictModel):
    id: str = Field(min_length=1,max_length=128)
    lat: float = Field(ge=-90,le=90)
    lon: float = Field(ge=-180,le=180)
    grams: int = Field(ge=0,le=100000000)
    crates: int = Field(ge=0,le=100000)
    earliest: int = Field(default=0,ge=0,le=86400)
    deadline: int = Field(default=7200,ge=0,le=86400)
    service: int = Field(default=120,ge=0,le=86400)

class VehicleInput(StrictModel):
    id: str = Field(min_length=1,max_length=128)
    grams: int = Field(gt=0,le=100000000)
    crates: int = Field(gt=0,le=100000)
    shift_end: int = Field(default=10800,gt=0,le=86400)

class BatchInput(StrictModel):
    depot: Annotated[list[float], Field(min_length=2,max_length=2)]
    orders: Annotated[list[OrderInput],Field(min_length=1,max_length=1000)]
    vehicles: Annotated[list[VehicleInput],Field(min_length=1,max_length=200)]
    routing: Literal['approximate','osrm'] = 'approximate'
    hard_deadlines: bool = False
    strategy: Literal['greedy','ortools','adaptive'] = 'adaptive'
    budget_ms: int = Field(default=2000,ge=1,le=30000)
    speed_kmh: float = Field(default=25,gt=0,le=150)
    road_factor: float = Field(default=1.35,ge=1,le=4)
    late_cost: int = Field(default=10,ge=0,le=100000)
    drop_cost: int = Field(default=100000,gt=0,le=100000000)

    def problem(self) -> Problem:
        return Problem(tuple(self.depot),tuple(Order(**o.model_dump()) for o in self.orders),tuple(Vehicle(**v.model_dump()) for v in self.vehicles),self.speed_kmh,self.road_factor,self.late_cost,self.drop_cost,hard_deadlines=self.hard_deadlines)

    @model_validator(mode='after')
    def validate_problem(self):
        p=self.problem()
        if self.routing == 'osrm' and len(self.orders) > 99:
            raise ValueError('OSRM mode supports up to 99 orders per batch')
        for o in p.orders:
            if not any(o.grams<=v.grams and o.crates<=v.crates for v in p.vehicles):
                raise ValueError(f'order {o.id} cannot fit any vehicle')
        return self
