import os

from crewai import LLM
from crewai import Agent, Crew, Process, Task
from crewai.project import CrewBase, agent, crew, task

from production_document_field_extractor.tools.image_optimizer import ImageOptimizerTool
from production_document_field_extractor.tools.document_compressor import DocumentCompressorTool





@CrewBase
class ProductionDocumentFieldExtractorCrew:
    """ProductionDocumentFieldExtractor crew"""

    
    @agent
    def document_extraction_specialist(self) -> Agent:
        
        
        return Agent(
            config=self.agents_config["document_extraction_specialist"],
            
            
            tools=[				ImageOptimizerTool(),
				DocumentCompressorTool()],
            reasoning=False,
            max_reasoning_attempts=None,
            inject_date=True,
            allow_delegation=False,
            max_iter=25,
            max_rpm=None,
            
            
            max_execution_time=None,
            llm=LLM(
                model="anthropic/claude-sonnet-4-20250514",
                
                
            ),
            
        )
        
    

    
    @task
    def extract_essential_document_fields(self) -> Task:
        return Task(
            config=self.tasks_config["extract_essential_document_fields"],
            markdown=False,
            
            
        )
    

    @crew
    def crew(self) -> Crew:
        """Creates the ProductionDocumentFieldExtractor crew"""

        return Crew(
            agents=self.agents,  # Automatically created by the @agent decorator
            tasks=self.tasks,  # Automatically created by the @task decorator
            process=Process.sequential,
            verbose=True,

            chat_llm=LLM(model="openai/gpt-4o-mini"),
        )


