from maspy import *
import random as rnd
from time import sleep
from threading import Lock

global_lock = Lock()
end_flag = 0
success = 0

class Parking(Environment):
    def __init__(self, env_name,nr_spots=1):
        super().__init__(env_name)
        self.create(Percept("problem_spots",(0,"loss"),"Spots",False))        
        self.create(Percept("problem_prices",(0,"expensive"),"Spots",False))  
        self.create(Percept("sold_spots",(0, "gain"),"Spots",False))        
        self.print(f"Starting parking with {nr_spots} spots")
        for n in range(1,nr_spots+1):
            self.create(Percept("spot",(n,"free"),"Spots",False))
    
    def park_spot(self, agt, spot_id):
        spot = self.get(Percept("spot",(spot_id,"free")))
        self.print(f"Driver {agt} parking on spot({spot_id})")
        if spot:
            self.change(spot,(spot_id,[agt]))
            return True
        else:
            self.print(f"Requested spot({spot_id}) unavailable")
            return None
    
    def leave_spot(self, agt):
        spot = self.get(Percept("spot",(Any,[agt])))
        if spot:
            gain = self.get(Percept("sold_spots",(Any,"gain")))  
            self.print(f"Driver {agt} leaving spot({spot.args[0]})")
            self.print(f"Quantity of gain {gain.args[0] + 1}")     
            self.change(gain,(gain.args[0] + 1, "gain"))     
            self.change(spot,(spot.args[0],"free"))
        else:
            self.print(f"Driver {agt} not found in any spot")

    def report_spot(self, agt, motivo): 
        if (motivo == "full"):
            loss = self.get(Percept("problem_spots",(Any,"loss")))          
            self.print(f"Agent is leaving {agt}")        
            self.print(f"Quantity of loss {loss.args[0]}")        
            self.change(loss,(loss.args[0] + 1, "loss"))
        elif (motivo == "price"):
            expensive = self.get(Percept("problem_prices",(Any,"expensive")))          
            self.print(f"Problem price {agt}")        
            self.print(f"Quantity of expensive {expensive.args[0]}")        
            self.change(expensive,(expensive.args[0] + 1, "expensive"))

    def report_close_park(self, agt):         
        self.print(f"CLOSING........")       
        loss = self.get(Percept("problem_spots",(Any,"loss")))          
        self.print(f"Quantity of loss {loss.args[0]}")        
        gain = self.get(Percept("sold_spots",(Any,"gain")))          
        self.print(f"Quantity of gain {gain.args[0]}")    
        expensive = self.get(Percept("problem_prices",(Any,"expensive")))          
        self.print(f"Quantity of expensive {expensive.args[0]}")  
        

class Manager(Agent):
    def __init__(self, agt_name=None, spotPrice=15, minPrice=10):
        super().__init__(agt_name,read_all_mail=True)
        self.add(Belief("spotPrice",spotPrice,adds_event=False))
        self.add(Belief("minPrice",minPrice,adds_event=False))
        self.add(Goal("broadcast_price"))
        self.print("Manager initialized")
        self.end_counter = 0
    
    @pl(gain,Goal("broadcast_price"), Belief("spotPrice",Any))
    def send_price(self,src,spot_price):
        self.print(f"Broadcasting spot price[{spot_price}] to all Agents in Parking Channel.")
        self.send(broadcast,achieve,Goal("checkPrice",spot_price),"Pk")
    
    @pl(gain,Goal("offer_answer",(Any,Any)), Belief("minPrice",Any))
    def offer_response(self,src,offer_answer,min_price):
        answer, self.price = offer_answer
        self.print(f"{self.cycle_counter} Received answer[{answer}] from {src}")
        match answer:
            case "reject":
                self.print(f"{self.cycle_counter} Given price[{self.price}] rejected by {src}")
                pass
            case "accept":
                self.print(f"{self.cycle_counter} Price accepted[{self.price}] by {src}. Choosing spot.")
                self.add(Goal("SendSpot",src),True)
            case "offer":
                if self.price < min_price:
                    counter_offer = (min_price+self.price)/1.8
                    counter_offer = round(counter_offer,2)
                    self.print(f"{self.cycle_counter} Price offered[{self.price}] from {src} too low. Counter-offer[{counter_offer}]")
                    self.send(src,achieve,Goal("checkPrice",counter_offer),"Pk")
                else:
                    self.print(f"{self.cycle_counter} Offered price from {src} accepted[{self.price}]. Choosing spot.")
                    self.add(Goal("SendSpot",src),True)
    
    @pl(gain,Goal("SendSpot",Any), Belief("spot",(Any,"free"),"Pk"))        
    def send_spot(self, src, agent, spot):
        spot_id = spot[0]
        self.print(f"{self.cycle_counter} Sending spot({spot_id}) to {agent}")
        self.send(agent,achieve,Goal("park",("Parking",spot_id)),"Pk")
    
    @pl(gain,Goal("SendSpot",Any))
    def unavailable_spot(self, src, agent):
        self.print(f"{self.cycle_counter} No spots available for {agent}")
        self.send(agent,tell,Belief("no_spots_available"),"Pk")

    @pl(gain,Belief("ReportProblemSpot"))
    def report_problem_spot(self, src):
        self.report_spot("full")

    @pl(gain,Belief("ExpensivePriceSpot"))
    def report_expensive_price(self, src):
        self.report_spot("price")

    @pl(gain,Goal("closePark"))
    def close_park(self,src):        
        self.report_close_park()
        self.stop_cycle()

    @pl(gain,Belief("spotClose"))
    def spot_close(self,src):        
        self.send(src,tell,Belief("no_spots_available"),"Pk")
    
    
class Driver(Agent):
    def __init__(self, agt_name, budget, counter, wait, wait_spot):
        super().__init__(agt_name)
        self.counter = counter
        self.wait_time = wait
        self.last_price = 0
        self.try_spot = 0
        self.add(Belief("budget",budget,adds_event=False))
        self.add(Belief("waitSpot",wait_spot,adds_event=False))
    
    @pl(gain,Goal("checkPrice",Any),Belief("budget",(Any,Any)))
    def check_price(self,src,given_price,budget):
        self.wait(rnd.random()*2)
        want_price, max_price  = budget
        self.add(Belief("offer_made",given_price,adds_event=False))
        if self.last_price == given_price:
            self.print(f"Rejecting price[{given_price}]. Same as last offer")
            answer = ("reject",given_price)
        elif given_price > 2*max_price:
            self.print(f"Rejecting price[{given_price}]. Too Higher than my max[{max_price}]")
            answer = ("reject",given_price)
        elif given_price <= want_price:
            self.print(f"Accepting price [{given_price}]. Wanted[{want_price}]")
            answer = ("accept",given_price)
        else:
            counter_offer = (want_price+given_price)/(self.counter+1.5)
            counter_offer = round(counter_offer,2)
            self.print(f"Making counter-offer for price[{given_price}]. Offering[{counter_offer}]")
            answer = ("offer",counter_offer)
            
        if answer[0] == "reject": 
            self.print("Ficou muito caro, vou embora!")             
            self.send(src,tell,Belief("ExpensivePriceSpot"),"Pk")            
            self.end_reasoning(src)
        else:
            self.add(Belief("offer_answer",answer,adds_event=False))
            self.send(src,achieve,Goal("offer_answer",answer),"Pk")
            self.last_price = given_price
    
    @pl(gain,Belief("no_spots_available"),Belief("waitSpot",(Any)))
    def no_spots(self,src, wait_spot):
        self.try_spot += 1 
        if (self.try_spot < 2):
            sleep(wait_spot)
            answer = ("accept",self.last_price)
            self.add(Belief("offer_answer",answer,adds_event=False))
            self.send(src,achieve,Goal("offer_answer",answer),"Pk")
            self.print("Continua procurando!")              
        else:
            self.print("Não deu certo, vou precisar ir embora!")  
            self.send(src,tell,Belief("ReportProblemSpot"),"Pk")            
            self.end_reasoning(src)
    
    @pl(gain,Goal("park",(Any,Any)))
    def park_on_spot(self,src,spot):
        park_name, spot_id = spot
        self.connect_to(park_name)
        self.print(f"Parking on spot({spot_id})")
        confirm = self.park_spot(spot_id)
        if confirm is None:
            self.send(src,tell,Belief("spotClose"),"Pk")                  
        else:
            sleep(self.wait_time)
            self.print(f"Leaving spot({spot_id})")
            self.leave_spot()
            self.disconnect_from(park_name)
            self.end_reasoning(src)
        
    def end_reasoning(self, src):
        global success 
        with self.lock:
            success += 1
        print(f"sucesso{success}")        
        self.stop_cycle()      
        if Admin().sys_running:           
            if Admin().running_class_agents("Drv") is False:            
                self.send(src,achieve,Goal("closePark"),"Pk")                

def main(num_agents: int = 1):
    park = Parking('Parking',2)
    park_ch = Channel("Pk")
    manager = Manager(spotPrice=15, minPrice=8)

    drv_settings: dict = {"budget": [(7,10),(8,14),(5,8),(12,14),(12,16)],
                    "counter": [0.4, 0.8, 1, 1.2, 1.4],
                    "wait": [0, 0.5, 0.7, 1, 1.5],
                    "wait_spot": [1, 1.3, 1.7, 2, 2.5]}
    driver_list: list = []
    for i in range(num_agents):
        budget = drv_settings["budget"][i%5]
        counter = drv_settings["counter"][(i*2)%5]
        wait = drv_settings["wait"][(i*4)%5]
        wait_spot = drv_settings["wait_spot"][(i*4)%5]
        drv = Driver("Drv",budget,counter,wait,wait_spot)
        driver_list.append(drv)
        
    manager.read_all_mail = False
    Admin().connect_to(manager, [park,park_ch])
    Admin().connect_to(driver_list, park_ch)
    Admin().start_system()

        
if __name__ == "__main__":
    main(15)